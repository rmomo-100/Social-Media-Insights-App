"""Shared types and helpers for source parsers."""
import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

import pandas as pd


def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


@dataclass
class Upload:
    """A user file. CSVs set `df` (+ `preamble`); workbooks set `sheets` (raw, headerless)."""
    name: str
    df: Optional[pd.DataFrame] = None
    preamble: list = field(default_factory=list)
    sheets: Optional[dict] = None

    @property
    def cols(self) -> set:
        return {norm(c) for c in self.df.columns} if self.df is not None else set()

    def col(self, *names):
        """Original column name matching one of the normalized `names`."""
        if self.df is None:
            return None
        lookup = {norm(c): c for c in self.df.columns}
        for n in names:
            if n in lookup:
                return lookup[n]
        return None


@dataclass
class Context:
    client_id: str
    today: dt.date = field(default_factory=dt.date.today)
    end_year: Optional[int] = None  # user override for exports whose dates have no year
    warnings: list = field(default_factory=list)
    assumptions: list = field(default_factory=list)

    def warn(self, msg):
        if msg not in self.warnings:
            self.warnings.append(msg)


@dataclass
class Parser:
    name: str
    platform: str
    detect: Callable[[Upload], bool]
    parse: Callable[[Upload, Context], list]


def to_num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return None if pd.isna(v) else float(v)
    s = str(v).strip().replace(",", "").replace("%", "")
    if s in ("", "-", "--", "n/a", "N/A", "nan"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def to_iso(v, with_time=False):
    """Parse a date-like value to ISO text; None when it isn't a date."""
    if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == "":
        return None
    try:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            ts = pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(v))
        else:
            ts = pd.to_datetime(str(v).strip(), errors="coerce")
    except Exception:
        return None
    if pd.isna(ts):
        return None
    return ts.strftime("%Y-%m-%d %H:%M") if with_time and (ts.hour or ts.minute) else ts.strftime("%Y-%m-%d")


def row(**kw):
    """Master row with defaults; client_id and source_file are stamped by the pipeline."""
    r = {"unit": "count"}
    r.update(kw)
    return r
