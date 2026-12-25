"""Evidence-based suggestions derived from each platform's available export metrics."""
import pandas as pd

PLATFORMS = ("Facebook", "Instagram", "LinkedIn", "TikTok", "YouTube")


def _platform_insights(data: pd.DataFrame, platform: str) -> list[tuple[str, str]]:
    insights = []
    daily = data[data["record_type"] == "daily_metric"].copy()
    daily["day"] = pd.to_datetime(daily["date"], errors="coerce")
    daily["amount"] = pd.to_numeric(daily["value"], errors="coerce")
    daily = daily.dropna(subset=["day", "amount"])
    preferred = ("views", "impressions") if platform in ("TikTok", "YouTube") else ("impressions", "views")
    values = pd.Series(dtype=float)
    for metric in preferred:
        values = daily[daily["metric"] == metric].groupby("day")["amount"].sum()
        if values.empty:
            continue
        start, end = values.index.min(), values.index.max()
        if values.max() > 0:
            peak = values.idxmax()
            text = (f"{values.sum():,.0f} {metric} were recorded across {len(values)} days with data "
                    f"from {start:%b %d, %Y} to {end:%b %d, %Y}. The highest recorded day was "
                    f"{peak:%b %d, %Y} with {values.max():,.0f} {metric}. "
                    "Review what was published around that day and test similar ideas.")
        else:
            text = (f"The export reports {values.sum():,.0f} {metric} across {len(values)} days with data "
                    f"from {start:%b %d, %Y} to {end:%b %d, %Y}. "
                    "Check the export period and test fresh content, then compare a later period.")
        insights.append(("Daily performance", text))
        interaction_metric = next((name for name in ("interactions", "engagements")
                                   if (daily["metric"] == name).any()), None)
        components = [interaction_metric] if interaction_metric else (
            ["likes", "comments", "shares"] if platform == "TikTok" else [])
        grouped = [daily[daily["metric"] == name].groupby("day")["amount"].sum() for name in components]
        if (values.sum() > 0 and grouped and
                all(not component.empty and component.index.equals(values.index) for component in grouped)):
            count = sum(component.sum() for component in grouped)
            label = interaction_metric or "likes, comments and shares"
            insights.append(("Daily engagement",
                             f"The same {len(values)} recorded days total {count:,.0f} {label}, "
                             f"or {count / values.sum():.2%} of {values.sum():,.0f} {metric}. "
                             "Compare this ratio over future periods with the same metric definitions."))
        break

    summaries = data[(data["record_type"] == "period_summary") & (data["metric"] == "impressions")].copy()
    summaries["amount"] = pd.to_numeric(summaries["value"], errors="coerce")
    summaries["end"] = pd.to_datetime(summaries["period_end"], errors="coerce")
    summaries["start"] = pd.to_datetime(summaries["period_start"], errors="coerce")
    summaries = summaries.dropna(subset=["amount"]).sort_values("end", ascending=False, na_position="last")
    if not summaries.empty:
        latest = summaries.iloc[0]
        redundant = (metric == "impressions" and not values.empty and
                     pd.notna(latest["start"]) and pd.notna(latest["end"]) and
                     values.index.min() == latest["start"] and values.index.max() == latest["end"] and
                     len(values) == (latest["end"] - latest["start"]).days + 1 and
                     values.sum() == latest["amount"])
        dates = (f" from {latest['start']:%b %d, %Y} to {latest['end']:%b %d, %Y}"
                 if pd.notna(latest["start"]) and pd.notna(latest["end"]) else " in the exported period")
        if not redundant:
            insights.append(("Account visibility",
                             f"The account recorded {latest['amount']:,.0f} impressions{dates}. "
                             "Compare the next export for the same length of time to assess visibility."))

    content = data[data["record_type"] == "content_item"].copy()
    content["amount"] = pd.to_numeric(content["value"], errors="coerce")
    content = content.dropna(subset=["content_id", "amount"])
    for metric in preferred:
        items = content[(content["metric"] == metric) & (content["amount"] > 0)]
        if items.empty:
            continue
        best = items.loc[items["amount"].idxmax()]
        title = best["content_title"]
        if pd.isna(title) or not str(title).strip():
            title = f"content ID {best['content_id']}"
        else:
            title = f"“{str(title).strip()}”"
        insights.append(("Content to revisit",
                         f"{title} had {best['amount']:,.0f} {metric}, the most among exported items with "
                         f"that metric. The post metric's reporting period may differ from account metrics. "
                         "Review its subject and format when planning a follow-up."))
        break

    if not insights:
        snapshots = data[(data["record_type"] == "daily_snapshot") & (data["metric"] == "followers")].copy()
        snapshots["day"] = pd.to_datetime(snapshots["date"], errors="coerce")
        snapshots["amount"] = pd.to_numeric(snapshots["value"], errors="coerce")
        snapshots = snapshots.dropna(subset=["day", "amount"]).sort_values("day")
        if not snapshots.empty:
            latest = snapshots.iloc[-1]
            insights.append(("Follower baseline",
                             f"The latest exported snapshot records {latest['amount']:,.0f} followers "
                             f"on {latest['day']:%b %d, %Y}. Keep exporting snapshots to track change over time."))
    return insights


def insights_by_platform(master: pd.DataFrame) -> dict[str, list[tuple[str, str]]]:
    """Return insights for every recognized platform present, without inventing missing metrics."""
    result = {}
    for platform in PLATFORMS:
        data = master[master["platform"] == platform]
        if data.empty:
            continue
        insights = youtube_insights(master) if platform == "YouTube" else _platform_insights(data, platform)
        if platform == "YouTube" and not insights:
            insights = _platform_insights(data, platform)
        result[platform] = insights or [("More data needed",
                                         "Upload daily performance, content or follower data for actionable insights.")]
    return result


def youtube_insights(master: pd.DataFrame) -> list[tuple[str, str]]:
    youtube = master[master["platform"] == "YouTube"]
    insights = []

    periods = youtube[(youtube["record_type"] == "content_period") & (youtube["metric"] == "views")].copy()
    if not periods.empty:
        periods["start"] = pd.to_datetime(periods["period_start"], errors="coerce")
        periods["end"] = pd.to_datetime(periods["period_end"], errors="coerce")
        periods["views"] = pd.to_numeric(periods["value"], errors="coerce")
        periods = periods.dropna(subset=["content_id", "start", "end", "views"])
        periods = periods[(periods["start"] <= periods["end"]) &
                          (periods["start"].dt.year == periods["end"].dt.year)]
        periods = periods.sort_values(["content_id", "start", "end"])
        # Yearly and daily exports for the same video can overlap; do not add them together.
        previous_end = periods.groupby("content_id")["end"].transform(lambda s: s.cummax().shift())
        if not (periods["start"] <= previous_end).any() and not periods.empty:
            yearly = periods.groupby(periods["start"].dt.year)["views"].sum()
            total = yearly.sum()
            if total > 0:
                year = yearly.idxmax()
                insights.append(("Peak year in exported data",
                                 f"{int(year)} accounts for {yearly[year]:,.0f} views "
                                 f"({yearly[year] / total:.1%} of the included period views). "
                                 "Review the topics and formats published around this period for ideas to test. "
                                 "This covers only videos and dates in the period export."))

    items = youtube[youtube["record_type"] == "content_item"].copy()
    if items.empty:
        return insights
    items["value"] = pd.to_numeric(items["value"], errors="coerce")
    items = items.dropna(subset=["content_id", "value"])
    if items.empty:
        return insights
    metrics = items.pivot_table(index="content_id", columns="metric", values="value", aggfunc="first")
    titles = items.groupby("content_id")["content_title"].first()

    def title(content_id):
        value = titles.get(content_id)
        return str(value).strip() if pd.notna(value) and str(value).strip() else str(content_id)

    if {"watch_time_hours", "views"} <= set(metrics.columns):
        watch = metrics[(metrics["watch_time_hours"] > 0) & (metrics["views"] > 0)]
        if not watch.empty:
            row = watch.loc[watch["watch_time_hours"].idxmax()]
            name = title(row.name)
            minutes = row["watch_time_hours"] * 60 / row["views"]
            insights.append(("Watch-time leader",
                             f"“{name}” generated {row['watch_time_hours']:,.2f} watch hours "
                             f"and {minutes:.2f} minutes per view in the export. "
                             "Review its structure and subject when planning a follow-up; "
                             "average minutes per view alone is not audience retention."))

    if {"thumbnail_impressions", "thumbnail_ctr"} <= set(metrics.columns):
        ctr = metrics[(metrics["thumbnail_impressions"] >= 100) &
                      metrics["thumbnail_ctr"].between(0, 100)]
        if not ctr.empty:
            row = ctr.sort_values("thumbnail_impressions", ascending=False).iloc[0]
            insights.append(("Thumbnail opportunity",
                             f"“{title(row.name)}” received {row['thumbnail_impressions']:,.0f} thumbnail impressions "
                             f"with a {row['thumbnail_ctr']:.2f}% click-through rate. "
                             "Test a different thumbnail or title and compare results over a similar period."))

    if {"views", "subscribers_gained"} <= set(metrics.columns):
        ranked = metrics[metrics["views"] > 0].sort_values("views", ascending=False).head(5)
        measured = ranked.dropna(subset=["subscribers_gained"])
        if not measured.empty:
            count = int((measured["subscribers_gained"] > 0).sum())
            insights.append(("Subscriber conversion",
                             f"{count} of {len(measured)} measured videos among the top "
                             f"{len(ranked)} by views gained subscribers. "
                             "Consider testing a clear subscribe call to action in strong-performing videos."))

    return insights
