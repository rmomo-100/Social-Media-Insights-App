from pathlib import PurePath

from .base import Parser, norm, row, to_num, to_iso

METRICS = {"views": "views", "reach": "reach", "impressions": "impressions", "likes": "likes",
           "comments": "comments", "shares": "shares", "saves": "saves", "follows": "new_followers",
           "profile visits": "profile_views", "plays": "views"}

COMBINED_SUMMARY = {
    "followers": "followers", "follows": "new_followers", "unfollows": "unfollows",
    "overall followers": "net_follows", "accounts engaged": "accounts_engaged",
    "content interactions": "interactions", "live video interactions": "live_interactions",
    "post interactions": "post_interactions", "post comments": "post_comments",
    "post likes": "post_likes", "post saves": "post_saves", "post shares": "post_shares",
    "reels interactions": "reel_interactions", "story interactions": "story_interactions",
    "video interactions": "video_interactions", "accounts reached": "reach",
    "impressions": "impressions", "profile visits": "profile_views",
}
COMBINED_CONTENT = {
    **METRICS, "accounts reached": "reach", "instagram plays": "views",
    "instagram comments": "comments", "instagram likes": "likes", "instagram saves": "saves",
    "instagram shares": "shares", "reactions": "reactions", "replies": "replies",
    "navigation": "navigation", "back": "back_taps", "forward": "forward_taps",
    "exited": "exits", "next story": "next_story_taps", "duration": "duration_seconds",
    "peak concurrent viewers": "peak_concurrent_viewers",
}
DEMOGRAPHICS = {
    "follower percentage by city": ("follower_share", "city"),
    "follower percentage by country": ("follower_share", "country"),
    "follower percentage by age for all genders": ("follower_share", "age_all"),
    "follower percentage by age for men": ("follower_share", "age_men"),
    "follower percentage by age for women": ("follower_share", "age_women"),
    "total follower percentage for men": ("follower_share", "gender"),
    "total follower percentage for women": ("follower_share", "gender"),
    "engaged account by follow type": ("engaged_accounts_share", "follow_type"),
}
DELTAS = {
    "non-followers": "non_follower_reach",
    "non-follower engaged accounts": "non_follower_engaged_accounts",
}


def detect_combined(up):
    return ({"section", "record_id", "record_timestamp", "metric", "breakdown_value", "value",
             "period_start", "period_end"} <= up.cols and
            bool(set(up.df[up.col("section")].str.lower()) & {"audience_insights", "profiles_reached"}) and
            bool(set(up.df[up.col("metric")].str.lower()) & {"content interactions", "accounts reached"}))


def parse_combined(up, ctx):
    rows = []
    unknown = set()
    content_types = {"posts": "post", "stories": "story", "reels": "reel", "live_videos": "live"}
    for _, source in up.df.iterrows():
        get = lambda key: source[up.col(key)] if up.col(key) else ""
        section, original = norm(get("section")), str(get("metric")).strip()
        metric = norm(original)
        value = to_num(get("value"))
        if value is None:
            continue
        period = dict(period_start=to_iso(get("period_start")), period_end=to_iso(get("period_end")))
        unit = norm(get("unit")) or "count"
        common = dict(value=value, unit=unit, source_metric=original, **period)
        if section in content_types:
            mapped = COMBINED_CONTENT.get(metric)
            media = str(get("media_file")).strip()
            timestamp = to_iso(get("record_timestamp"), with_time=True)
            record_id = str(get("record_id")).strip()
            content_id = PurePath(media.replace("\\", "/")).stem if media else (
                f"{record_id}_{timestamp}" if record_id and timestamp else "")
            if not mapped:
                unknown.add(f"{section}: {original}")
            elif not content_id:
                ctx.warn(f"{up.name}: skipped content with no media ID or dated record ID")
            else:
                common["unit"] = "seconds" if mapped == "duration_seconds" else unit
                rows.append(row(record_type="content_item", content_id=content_id,
                                content_type=content_types[section], content_title=str(get("caption")).strip() or None,
                                content_published_at=timestamp, metric=mapped, **common))
        elif metric in DEMOGRAPHICS:
            mapped, dimension = DEMOGRAPHICS[metric]
            dimension_value = str(get("breakdown_value")).strip()
            if dimension == "gender" and not dimension_value:
                dimension_value = metric.rsplit(" ", 1)[-1]
            if dimension_value:
                rows.append(row(record_type="audience_demographic", metric=mapped, dimension=dimension,
                                dimension_value=dimension_value, **common))
            else:
                ctx.warn(f"{up.name}: skipped {original} without a demographic value")
        elif metric.endswith(" follower activity"):
            weekday = metric.removesuffix(" follower activity")
            rows.append(row(record_type="audience_activity", metric="active_followers",
                            dimension="weekday", dimension_value=weekday, **common))
        elif metric.endswith(" delta"):
            name = metric.removesuffix(" delta")
            mapped = DELTAS.get(name) or COMBINED_SUMMARY.get(name)
            if mapped:
                rows.append(row(record_type="period_delta", metric=f"{mapped}_change_pct",
                                comparison_period=str(get("comparison_period")).strip() or None, **common))
            else:
                unknown.add(f"{section}: {original}")
        else:
            if section == "profiles_reached" and metric in ("followers", "non-followers") and unit == "percent":
                mapped = "reach_follower_share" if metric == "followers" else "reach_non_follower_share"
            else:
                mapped = COMBINED_SUMMARY.get(metric)
            if mapped:
                rows.append(row(record_type="period_summary", metric=mapped, **common))
            else:
                unknown.add(f"{section}: {original}")
    if unknown:
        ctx.warn(f"{up.name}: unsupported Instagram metrics: {', '.join(sorted(unknown))}")
    return rows


def detect_content(up):
    # Meta Business Suite content export for Instagram (accounts, not Facebook pages).
    return {"post id", "permalink", "post type"} <= up.cols and (
        "account username" in up.cols or "account name" in up.cols) and "page name" not in up.cols


def parse_content(up, ctx):
    c_id, c_type, c_desc = up.col("post id"), up.col("post type"), up.col("description")
    c_url, c_pub = up.col("permalink"), up.col("publish time", "publish date")
    rows = []
    for _, r in up.df.iterrows():
        cid = str(r[c_id]).strip()
        if not cid:
            continue
        meta = dict(content_id=cid, content_type=str(r[c_type]).strip().lower() or "post",
                    content_title=(str(r[c_desc]).strip() if c_desc else "") or None,
                    content_url=str(r[c_url]).strip() if c_url else None,
                    content_published_at=to_iso(r[c_pub], with_time=True) if c_pub else None)
        for c in up.df.columns:
            m = METRICS.get(c.strip().lower())
            v = to_num(r[c])
            if m and v is not None:
                rows.append(row(record_type="content_item", metric=m, value=v, source_metric=c, **meta))
        c_dur = up.col("duration (sec)", "duration")
        if c_dur and to_num(r[c_dur]) is not None:
            rows.append(row(record_type="content_item", metric="duration_seconds", value=to_num(r[c_dur]),
                            unit="seconds", source_metric=c_dur, **meta))
    return rows


PARSERS = [Parser("Instagram content export", "Instagram", detect_content, parse_content),
           Parser("Instagram combined analytics export", "Instagram", detect_combined, parse_combined)]
