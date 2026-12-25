import re

import pandas as pd

from .base import Parser, row, to_num, to_iso, norm

POST_METRICS = {"impressions": "impressions", "members reached": "reach", "reach": "reach",
                "reactions": "reactions", "comments": "comments", "reposts": "reposts", "saves": "saves",
                "sends": "sends", "profile viewers": "profile_views", "followers gained": "new_followers",
                "custom button engagements": "custom_button_engagements",
                "impressions (in-network)": "impressions_in_network", "impressions (out-of-network)":
                "impressions_out_of_network"}


def _find(sheets, *keys):
    for name, raw in sheets.items():
        if any(k in norm(name) for k in keys):
            return raw
    return None


def _table(raw, must):
    """First row containing all `must` labels becomes the header; returns a DataFrame or None."""
    for i in range(min(len(raw), 40)):
        cells = [norm(x) if not pd.isna(x) else "" for x in raw.iloc[i]]
        if all(any(m in c for c in cells) for m in must):
            body = raw.iloc[i + 1:].copy()
            body.columns = [str(x).strip() if not pd.isna(x) else f"_{j}" for j, x in enumerate(raw.iloc[i])]
            return body.dropna(how="all")
    return None


def _col(df, *names):
    for c in df.columns:
        if any(norm(c).startswith(n) for n in names):
            return c
    return None


def detect(up):
    if not up.sheets:
        return False
    names = " ".join(norm(n) for n in up.sheets)
    return any(k in names for k in ("discovery", "engagement", "followers", "recent posts", "top posts")) and \
        any(k in names for k in ("discovery", "engagement", "posts"))


def _activity_id(url):
    m = re.search(r"(?:activity[:-]|share[:-]|ugcPost[:-])(\d{10,})", str(url))
    return m.group(1) if m else re.sub(r"\W+", "", str(url))[-24:]


def parse(up, ctx):
    rows = []
    s = up.sheets
    eng = _find(s, "engagement")
    if eng is not None and (t := _table(eng, ["date"])) is not None:
        for _, r in t.iterrows():
            d = to_iso(r[_col(t, "date")])
            for key, metric in (("impressions", "impressions"), ("engagements", "engagements")):
                c = _col(t, key)
                if d and c and to_num(r[c]) is not None:
                    rows.append(row(record_type="daily_metric", date=d, metric=metric, value=to_num(r[c]),
                                    source_metric=c))
    fol = _find(s, "followers")
    if fol is not None:
        for _, r in fol.iterrows():
            text = " ".join(str(x) for x in r if not pd.isna(x))
            m = re.search(r"total followers on (\d{1,2}/\d{1,2}/\d{4})", text, re.I)
            if m:
                nums = [to_num(x) for x in r if to_num(x) is not None]
                if nums:
                    rows.append(row(record_type="daily_snapshot", date=to_iso(m.group(1)), metric="followers",
                                    value=nums[-1], source_metric=text.split("  ")[0][:60]))
        t = _table(fol, ["date", "new followers"])
        if t is not None:
            for _, r in t.iterrows():
                d, c = to_iso(r[_col(t, "date")]), _col(t, "new followers")
                if d and to_num(r[c]) is not None:
                    rows.append(row(record_type="daily_metric", date=d, metric="new_followers",
                                    value=to_num(r[c]), source_metric=c))
    disc = _find(s, "discovery")
    if disc is not None:
        period_start = period_end = None
        for _, r in disc.iterrows():
            vals = [x for x in r if not pd.isna(x)]
            if len(vals) >= 2 and norm(vals[0]) == "overall performance":
                dates = re.findall(r"\d{1,2}/\d{1,2}/\d{4}", str(vals[1]))
                if len(dates) == 2:
                    period_start, period_end = map(to_iso, dates)
            if len(vals) >= 2 and norm(vals[0]) in ("impressions", "members reached"):
                rows.append(row(record_type="period_summary", metric=POST_METRICS[norm(vals[0])],
                                period_start=period_start, period_end=period_end,
                                value=to_num(vals[1]), source_metric=str(vals[0])))
    posts = _find(s, "recent posts", "top posts", "posts")
    if posts is not None and (t := _table(posts, ["url"])) is not None:
        c_url, c_pub = _col(t, "post url", "url", "link"), _col(t, "post publish date", "created date", "date")
        for _, r in t.iterrows():
            url = r[c_url]
            if pd.isna(url) or not str(url).strip():
                continue
            meta = dict(content_id=_activity_id(url), content_type="text", content_url=str(url).strip(),
                        content_published_at=to_iso(r[c_pub]) if c_pub else None)
            for c in t.columns:
                m = POST_METRICS.get(norm(c))
                v = to_num(r[c])
                if m and v is not None:
                    rows.append(row(record_type="content_item", metric=m, value=v, source_metric=c, **meta))
    demo = _find(s, "demographics")
    if demo is not None and (t := _table(demo, ["value"])) is not None:
        c_cat, c_val = _col(t, "top demographics", "category", "demographic", "_0"), _col(t, "value")
        c_pct = _col(t, "percentage", "%")
        if not (c_cat and c_val and c_pct):
            ctx.warn(f"{up.name}: LinkedIn demographics columns were not recognized; other sheets were imported")
        else:
            for _, r in t.iterrows():
                v = to_num(r[c_pct])
                if v is not None and not pd.isna(r[c_val]) and not pd.isna(r[c_cat]):
                    dim = re.sub(r"\W+", "_", norm(r[c_cat])).strip("_")
                    pct = v if isinstance(r[c_pct], str) and "%" in r[c_pct] else v * 100 if v <= 1 else v
                    rows.append(row(record_type="audience_demographic", metric="follower_share", dimension=dim,
                                    dimension_value=str(r[c_val]).strip(), value=pct,
                                    unit="percent", source_metric=c_pct))
    return rows


PARSERS = [Parser("LinkedIn analytics workbook", "LinkedIn", detect, parse)]
