"""Date-partitioned Parquet with atomic writes.

Layout: <root>/trade_date=YYYY-MM-DD/part-0.parquet  (hive style, so DuckDB prunes partitions on date filters)

Atomicity: data is written fully into <root>/_staging/<uuid>/ first and only then made visible with a single
rename on the same filesystem:
  * new partition      -> os.rename(staging_dir, partition_dir)          (atomic directory rename)
  * existing partition -> os.replace(staging_file, partition_dir/part-0)  (atomic file replace)
A crash at any point leaves either the old partition or the new one visible, never half a file."""
from __future__ import annotations

import os
import shutil
import uuid
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

PART = "part-0.parquet"


class PartitionWriter:
    def __init__(self, root: Path, schema: pa.Schema | None = None, compression: str = "zstd"):
        self.root = Path(root)
        self.schema = schema
        self.compression = compression
        self.staging = self.root / "_staging"

    def partition_dir(self, d: date) -> Path:
        return self.root / f"trade_date={d.isoformat()}"

    def cleanup_staging(self) -> int:
        """Remove leftovers of crashed writes. Safe: staging is never read."""
        n = 0
        if self.staging.exists():
            for p in self.staging.iterdir():
                shutil.rmtree(p, ignore_errors=True)
                n += 1
        return n

    def _to_table(self, df: pd.DataFrame) -> pa.Table:
        if "trade_date" in df.columns:
            df = df.drop(columns="trade_date")   # lives in the directory name
        if self.schema is not None:
            return pa.Table.from_pandas(df, schema=self.schema, preserve_index=False)
        return pa.Table.from_pandas(df, preserve_index=False)

    def write(self, d: date, df: pd.DataFrame) -> Path:
        table = self._to_table(df)
        stage = self.staging / uuid.uuid4().hex
        stage.mkdir(parents=True)
        staged_file = stage / PART
        pq.write_table(table, staged_file, compression=self.compression)
        with open(staged_file, "rb") as fh:
            os.fsync(fh.fileno())
        self._commit(stage, d)
        return self.partition_dir(d) / PART

    def _commit(self, stage: Path, d: date) -> None:
        target = self.partition_dir(d)
        if target.exists():
            os.replace(stage / PART, target / PART)
            shutil.rmtree(stage, ignore_errors=True)
        else:
            os.rename(stage, target)

    def read(self, d: date) -> pd.DataFrame:
        df = pq.read_table(self.partition_dir(d) / PART).to_pandas()
        df.insert(0, "trade_date", pd.Timestamp(d).date())
        return df

    def exists(self, d: date) -> bool:
        return (self.partition_dir(d) / PART).exists()

    def delete(self, d: date) -> None:
        shutil.rmtree(self.partition_dir(d), ignore_errors=True)

    def dates(self) -> list[date]:
        return sorted(date.fromisoformat(p.name.split("=", 1)[1]) for p in self.root.glob("trade_date=*")
                      if (p / PART).exists())

    def glob(self) -> str:
        return str(self.root / "trade_date=*" / "*.parquet")

    def size_bytes(self) -> int:
        return sum(f.stat().st_size for f in self.root.glob("trade_date=*/*.parquet"))
