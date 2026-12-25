import re

from .base import Parser, row, to_num, to_iso

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DAILY = {"video views": "views", "profile views": "profile_views", "likes": "likes",
         "comments": "comments", "shares": "shares"}


def _month_day(s):
    s = str(s).strip()
    m = re.match(r"^([A-Za-z]+)\.?\s+(\d{1,2})$", s) or None
    if m:
        mon, day = m.group(1), m.group(2)
    else:
        m = re.match(r"^(\d{1,2})\s+([A-Za-z]+)\.?$", s)
        if not m:
            return None
        day, mon = m.group(1), m.group(2)
    mon = MONTHS.get(mon[:3].lower())
    return (mon, int(day)) if mon else None


def resolve_dates(values, ctx):
    """ISO dates for TikTok date cells, inferring the missing year from the export itself.

    TikTok exports a rolling window with dates like "March 5". The newest date is assumed to be the
    latest such date that is not in the future (or ctx.end_year when the user gave one); years are then
    counted backwards each time the sequence wraps past January.
    """
    mds = [_month_day(v) for v in values]
    if all(md is None for md in mds):  # dates already carry a year
        return [to_iso(v) for v in values]
    doy = [md[0] * 31 + md[1] if md else None for md in mds]
    seq = [x for x in doy if x is not None]
    asc = sum(1 for a, b in zip(seq, seq[1:]) if b - a < -186)
    desc = sum(1 for a, b in zip(seq, seq[1:]) if b - a > 186)
    descending = desc > asc
    idx = [i for i, x in enumerate(doy) if x is not None]
    chrono = idx[::-1] if descending else idx
    last_md = mds[chrono[-1]]
    if ctx.end_year:
        year = ctx.end_year
    else:
        t = ctx.today
        year = t.year if (last_md[0], last_md[1]) <= (t.month, t.day) else t.year - 1
        ctx.assumptions.append(
            f"TikTok dates have no year; assumed the newest date ({last_md[0]:02d}/{last_md[1]:02d}) is in {year}. "
            "Set the TikTok year in the sidebar if that is wrong.")
    out = [None] * len(values)
    for pos in range(len(chrono) - 1, -1, -1):
        i = chrono[pos]
        if pos < len(chrono) - 1 and doy[i] > doy[chrono[pos + 1]]:
            year -= 1
        try:
            out[i] = f"{year:04d}-{mds[i][0]:02d}-{mds[i][1]:02d}"
        except Exception:
            out[i] = None
        if out[i]:
            import datetime as dt
            try:
                dt.date.fromisoformat(out[i])
            except ValueError:
                ctx.warn(f"Skipped impossible TikTok date {mds[i][0]}/{mds[i][1]} in {year}")
                out[i] = None
    return out


def detect_daily(up):
    return {"date", "video views", "likes"} <= up.cols and "followers" not in up.cols


def parse_daily(up, ctx):
    dates = resolve_dates(list(up.df[up.col("date")]), ctx)
    rows = []
    for (_, r), d in zip(up.df.iterrows(), dates):
        if not d:
            continue
        for src, metric in DAILY.items():
            c = up.col(src)
            v = to_num(r[c]) if c else None
            if v is not None:
                rows.append(row(record_type="daily_metric", date=d, metric=metric, value=v, source_metric=c))
    return rows


def detect_followers(up):
    return {"date", "followers"} <= up.cols and "difference in followers from previous day" in up.cols


def parse_followers(up, ctx):
    dates = resolve_dates(list(up.df[up.col("date")]), ctx)
    c_f, c_d = up.col("followers"), up.col("difference in followers from previous day")
    rows = []
    for (_, r), d in zip(up.df.iterrows(), dates):
        if not d:
            continue
        if to_num(r[c_f]) is not None:
            rows.append(row(record_type="daily_snapshot", date=d, metric="followers",
                            value=to_num(r[c_f]), source_metric=c_f))
        if to_num(r[c_d]) is not None:
            rows.append(row(record_type="daily_metric", date=d, metric="net_follows",
                            value=to_num(r[c_d]), source_metric=c_d))
    return rows


def detect_activity(up):
    return {"date", "hour", "active followers"} <= up.cols


def parse_activity(up, ctx):
    dates = resolve_dates(list(up.df[up.col("date")]), ctx)
    c_h, c_v = up.col("hour"), up.col("active followers")
    rows = []
    for (_, r), d in zip(up.df.iterrows(), dates):
        h, v = to_num(r[c_h]), to_num(r[c_v])
        if d and h is not None and v is not None:
            rows.append(row(record_type="audience_activity", date=d, hour=int(h), metric="active_followers",
                            dimension="hour", dimension_value=str(int(h)), value=v, source_metric=c_v))
    return rows


def _audience(dim, label_cols):
    def detect(up):
        return "distribution" in up.cols and any(c in up.cols for c in label_cols)

    def parse(up, ctx):
        c_l = up.col(*label_cols)
        c_v = up.col("distribution")
        rows = []
        for _, r in up.df.iterrows():
            v = to_num(r[c_v])
            if v is not None and str(r[c_l]).strip():
                rows.append(row(record_type="audience_demographic", metric="distribution", dimension=dim,
                                dimension_value=str(r[c_l]).strip(), value=v, unit="percent", source_metric=c_v))
        return rows
    return detect, parse


_g = _audience("gender", ["gender"])
_t = _audience("country", ["top territories", "territory", "country", "country/region"])

PARSERS = [
    Parser("TikTok daily overview", "TikTok", detect_daily, parse_daily),
    Parser("TikTok follower history", "TikTok", detect_followers, parse_followers),
    Parser("TikTok follower activity", "TikTok", detect_activity, parse_activity),
    Parser("TikTok follower gender", "TikTok", *_g),
    Parser("TikTok follower territories", "TikTok", *_t),
]
