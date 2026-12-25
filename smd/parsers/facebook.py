from .base import Parser, row, to_num, to_iso, norm

METRICS = {"views": "views", "viewers": "reach", "reach": "reach", "interactions": "interactions",
           "impressions": "impressions", "comments and replies": "comments", "comments": "comments",
           "reactions": "reactions", "net follows": "net_follows", "follows": "new_followers",
           "link clicks": "link_clicks", "shares": "shares"}


def _metric_from_preamble(up):
    for line in up.preamble:
        n = norm(line)
        if n and not n.startswith("sep=") and n in METRICS:
            return n
    return None


def detect_wide(up):
    # Meta Business Suite page export with one column per metric (no TikTok/post-level columns).
    return ("date" in up.cols and len(up.cols & set(METRICS)) >= 2 and "video views" not in up.cols
            and "permalink" not in up.cols and "post id" not in up.cols)


def parse_wide(up, ctx):
    c_date = up.col("date")
    rows = []
    for _, r in up.df.iterrows():
        d = to_iso(r[c_date])
        if not d:
            continue
        for c in up.df.columns:
            m = METRICS.get(norm(c))
            v = to_num(r[c])
            if m and norm(c) != "date" and v is not None:
                rows.append(row(record_type="daily_metric", date=d, metric=m, value=v, source_metric=c))
    return rows


def detect_single(up):
    return up.cols == {"date", "primary"} and _metric_from_preamble(up) is not None


def parse_single(up, ctx):
    src = _metric_from_preamble(up)
    rows = []
    for _, r in up.df.iterrows():
        d, v = to_iso(r[up.col("date")]), to_num(r[up.col("primary")])
        if d and v is not None:
            rows.append(row(record_type="daily_metric", date=d, metric=METRICS[src], value=v,
                            source_metric=src.title()))
    return rows


PARSERS = [
    Parser("Facebook page daily metrics", "Facebook", detect_wide, parse_wide),
    Parser("Facebook single-metric export", "Facebook", detect_single, parse_single),
]
