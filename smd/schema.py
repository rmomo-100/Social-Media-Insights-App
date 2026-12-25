"""Master-data schema shared by every parser, the store and the dashboard."""
import pandas as pd

COLUMNS = ["client_id", "record_type", "platform", "date", "hour", "period_start", "period_end",
           "content_id", "content_type", "content_title", "content_url", "content_published_at",
           "metric", "dimension", "dimension_value", "value", "unit", "comparison_period",
           "source_file", "source_metric"]
MASTER_COLUMNS = COLUMNS + ["row_key"]

# One row per (client, platform, record type, date, hour, period, content, metric, dimension).
KEY_COLS = ["client_id", "platform", "record_type", "date", "hour", "period_start", "period_end",
            "content_id", "metric", "dimension", "dimension_value"]


def _norm(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    s = str(v).strip()
    return s[:-2] if s.endswith(".0") and s[:-2].isdigit() else s


def add_keys(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in COLUMNS:
        if c not in df:
            df[c] = None
    df["row_key"] = [
        "|".join(_norm(v) for v in row) for row in df[KEY_COLS].itertuples(index=False, name=None)
    ]
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df[MASTER_COLUMNS]
