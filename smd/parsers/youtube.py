import io
import re

from .base import Parser, row, to_num, to_iso, norm

YT_ID = re.compile(r"[\w-]{11}")


def _is_table(up):
    return {"content", "views"} <= up.cols and bool(up.cols & {"duration", "watch time (hours)"}) and "date" not in up.cols


def _is_chart(up):
    return {"content", "views", "date"} <= up.cols and "watch time (hours)" not in up.cols


def _meta(r, up):
    c_t, c_p = up.col("video title"), up.col("video publish time")
    return dict(content_id=str(r[up.col("content")]).strip(), content_type="video",
                content_title=str(r[c_t]).strip() if c_t else None,
                content_published_at=to_iso(r[c_p]) if c_p else None)


def _url(cid):
    return f"https://www.youtube.com/watch?v={cid}"


def parse_table(up, ctx):
    spec = [("duration", "duration_seconds", "seconds"), ("views", "views", "count"),
            ("watch time (hours)", "watch_time_hours", "hours"), ("subscribers", "subscribers_gained", "count"),
            ("impressions", "thumbnail_impressions", "count"),
            ("thumbnail impressions", "thumbnail_impressions", "count"),
            ("impressions click-through rate (%)", "thumbnail_ctr", "percent"),
            ("thumbnail click-through rate (%)", "thumbnail_ctr", "percent")]
    rows = []
    for _, r in up.df.iterrows():
        cid = str(r[up.col("content")]).strip()
        if not cid or cid.lower() == "total":
            continue
        meta = _meta(r, up)
        meta["content_url"] = _url(cid)
        for src, m, unit in spec:
            c = up.col(src)
            v = to_num(r[c]) if c else None
            if v is not None:
                rows.append(row(record_type="content_item", metric=m, value=v, unit=unit, source_metric=c, **meta))
    return rows


def parse_chart(up, ctx):
    c_d, c_v = up.col("date"), up.col("views")
    rows = []
    for _, r in up.df.iterrows():
        cid = str(r[up.col("content")]).strip()
        v = to_num(r[c_v])
        raw = str(r[c_d]).strip()
        if not cid or cid.lower() == "total" or v is None:
            continue
        if re.fullmatch(r"\d{4}", raw):  # yearly buckets
            start, end = f"{raw}-01-01", f"{raw}-12-31"
        else:
            start = end = to_iso(raw)
        if not start:
            continue
        meta = _meta(r, up)
        meta["content_url"] = _url(cid)
        rows.append(row(record_type="content_period", period_start=start, period_end=end, metric="views",
                        value=v, source_metric=c_v, **meta))
    return rows


PARSERS = [Parser("YouTube Studio table data", "YouTube", _is_table, parse_table),
           Parser("YouTube Studio chart data", "YouTube", _is_chart, parse_chart)]
