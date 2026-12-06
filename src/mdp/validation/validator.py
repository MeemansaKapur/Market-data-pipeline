from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .rules import DatasetRule, Finding, Rule, RowRule, Severity, ValidationContext


@dataclass
class ValidationResult:
    clean: pd.DataFrame            # rows with no ERROR; column warn_flags lists WARN rules hit
    quarantine: pd.DataFrame       # rows with >= 1 ERROR; column reasons lists every rule hit
    rule_counts: dict[str, int]    # rows (or files, for dataset rules) flagged per rule
    findings: list[Finding] = field(default_factory=list)
    masks: dict[str, pd.Series] = field(default_factory=dict)

    @property
    def rows_warned(self) -> int:
        return int((self.clean["warn_flags"] != "").sum())


class Validator:
    def __init__(self, rules: list[Rule]):
        self.rules = rules

    def run(self, df: pd.DataFrame, ctx: ValidationContext) -> ValidationResult:
        df = df.reset_index(drop=True)
        masks: dict[str, pd.Series] = {}
        findings: list[Finding] = []
        counts: dict[str, int] = {}
        for rule in self.rules:
            if isinstance(rule, RowRule):
                m = rule.check(df, ctx).reindex(df.index).fillna(False).astype(bool)
                masks[rule.name] = m
                counts[rule.name] = int(m.sum())
            elif isinstance(rule, DatasetRule):
                fs = rule.check(df, ctx)
                findings += fs
                counts[rule.name] = sum(f.count for f in fs)

        def labels(names: list[str]) -> pd.Series:
            out = pd.Series("", index=df.index)
            for n in names:
                out = out.where(~masks[n], out + n + ";")
            return out.str.rstrip(";")

        errors = [r.name for r in self.rules if isinstance(r, RowRule) and r.severity == Severity.ERROR]
        warns = [r.name for r in self.rules if isinstance(r, RowRule) and r.severity == Severity.WARN]
        is_error = pd.concat([masks[n] for n in errors], axis=1).any(axis=1) if errors else pd.Series(False, index=df.index)
        clean = df[~is_error].assign(warn_flags=labels(warns)[~is_error])
        quarantine = df[is_error].assign(reasons=labels(errors + warns)[is_error])
        return ValidationResult(clean.reset_index(drop=True), quarantine.reset_index(drop=True), counts, findings, masks)
