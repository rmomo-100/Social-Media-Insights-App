import io
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from smd.dashboard import build_workbook
from smd.insights import insights_by_platform, youtube_insights
from smd.pipeline import Report
from smd.schema import add_keys


def master(rows):
    return add_keys(pd.DataFrame([
        {"client_id": "client", "platform": "YouTube", **row} for row in rows
    ]))


def item(content_id, metric, value, title=None):
    return {"record_type": "content_item", "content_id": content_id, "metric": metric,
            "value": value, "content_title": title or content_id}


def period(content_id, start, end, value):
    return {"record_type": "content_period", "content_id": content_id, "metric": "views",
            "period_start": start, "period_end": end, "value": value}


def test_insights_use_available_metrics_and_appear_in_workbook():
    rows = [
        period("a", "2024-01-01", "2024-12-31", 20),
        period("a", "2025-01-01", "2025-12-31", 80),
        item("a", "views", 100, "A story"),
        item("a", "watch_time_hours", 2, "A story"),
        item("a", "thumbnail_impressions", 200, "A story"),
        item("a", "thumbnail_ctr", 1.5, "A story"),
        item("a", "subscribers_gained", 2, "A story"),
        item("b", "views", 50),
        item("b", "subscribers_gained", 0),
    ]
    data = master(rows)
    insights = dict(youtube_insights(data))
    assert "80 views (80.0% of the included period views)" in insights["Peak year in exported data"]
    assert "2.00 watch hours" in insights["Watch-time leader"]
    assert "1.20 minutes per view" in insights["Watch-time leader"]
    assert "200 thumbnail impressions" in insights["Thumbnail opportunity"]
    assert "1.50%" in insights["Thumbnail opportunity"]
    assert "1 of 2 measured videos" in insights["Subscriber conversion"]
    sheet = load_workbook(io.BytesIO(build_workbook(data)))["Dashboard"]
    assert "Key Insights" in sheet["B72"].value
    assert sheet["B74"].value == "YouTube - Peak year in exported data: " + insights["Peak year in exported data"]


def test_missing_metrics_and_overlapping_periods_do_not_produce_misleading_insights():
    data = master([
        period("a", "2025-01-01", "2025-12-31", 100),
        period("a", "2025-01-02", "2025-01-02", 10),
        item("a", "views", 0),
        item("a", "watch_time_hours", 1),
        item("a", "thumbnail_impressions", 99),
        item("a", "thumbnail_ctr", 12),
    ])
    assert youtube_insights(data) == []


def test_app_renders_dashboard_and_insights():
    from streamlit.testing.v1 import AppTest

    data = master([
        item("a", "views", 100, "A story"),
        item("a", "watch_time_hours", 2, "A story"),
        {"record_type": "daily_metric", "date": "2025-03-01", "metric": "views", "value": 20},
        {"record_type": "daily_metric", "date": "2025-04-01", "metric": "views", "value": 30},
    ])
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "app.py")
    app.session_state["result"] = (
        data, Report(detected=[("export.csv", "test", "YouTube", 4)], platforms_found=["YouTube"]), "client"
    )
    app.run(timeout=30)
    assert not app.exception
    assert any("Key Insights & Strategic Recommendations" in x.value for x in app.subheader)
    assert any("A story" in x.value and "2.00 watch hours" in x.value for x in app.markdown)


def test_app_handles_daily_data_without_a_recognized_platform():
    from streamlit.testing.v1 import AppTest

    data = master([
        {"record_type": "daily_metric", "date": "2025-03-01", "metric": "views", "value": 20},
    ])
    data["platform"] = "Unknown"

    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "app.py")
    app.session_state["result"] = (
        data, Report(detected=[("export.csv", "test", "Unknown", 1)], platforms_found=["Unknown"]), "client"
    )
    app.run(timeout=30)
    assert not app.exception
    assert any("Upload daily views or impressions for a recognized platform" in x.value for x in app.caption)


def test_insights_cover_uploaded_platforms_without_conflating_metrics():
    rows = [
        {"platform": "Facebook", "record_type": "daily_metric", "date": "2026-01-01",
         "metric": "impressions", "value": 20},
        {"platform": "Facebook", "record_type": "daily_metric", "date": "2026-01-02",
         "metric": "impressions", "value": 30},
        {"platform": "Facebook", "record_type": "daily_metric", "date": "2026-01-01",
         "metric": "interactions", "value": 2},
        {"platform": "Facebook", "record_type": "daily_metric", "date": "2026-01-02",
         "metric": "interactions", "value": 3},
        {"platform": "Instagram", "record_type": "period_summary", "metric": "impressions", "value": 100,
         "period_start": "2026-01-01", "period_end": "2026-01-31"},
        {"platform": "Instagram", "record_type": "content_item", "content_id": "a",
         "content_title": "A post", "metric": "impressions", "value": 40},
        {"platform": "LinkedIn", "record_type": "daily_metric", "date": "2026-01-01",
         "metric": "impressions", "value": 0},
        {"platform": "LinkedIn", "record_type": "content_item", "content_id": "b",
         "metric": "impressions", "value": 55},
        {"platform": "TikTok", "record_type": "daily_metric", "date": "2026-02-01",
         "metric": "views", "value": 60},
        {"platform": "YouTube", **item("c", "views", 100)},
        {"platform": "YouTube", **item("c", "watch_time_hours", 2)},
    ]
    data = add_keys(pd.DataFrame([{"client_id": "c", **r} for r in rows]))
    insights = insights_by_platform(data)
    assert list(insights) == ["Facebook", "Instagram", "LinkedIn", "TikTok", "YouTube"]
    assert "50 impressions" in dict(insights["Facebook"])["Daily performance"]
    assert "Jan 02, 2026" in dict(insights["Facebook"])["Daily performance"]
    assert "5 interactions" in dict(insights["Facebook"])["Daily engagement"]
    assert "10.00%" in dict(insights["Facebook"])["Daily engagement"]
    assert "100 impressions" in dict(insights["Instagram"])["Account visibility"]
    assert "40 impressions" in dict(insights["Instagram"])["Content to revisit"]
    assert "0 impressions" in dict(insights["LinkedIn"])["Daily performance"]
    assert "55 impressions" in dict(insights["LinkedIn"])["Content to revisit"]
    assert "60 views" in dict(insights["TikTok"])["Daily performance"]
    assert "2.00 watch hours" in dict(insights["YouTube"])["Watch-time leader"]
    sheet = load_workbook(io.BytesIO(build_workbook(data)))["Dashboard"]
    values = [sheet.cell(row, 2).value for row in range(74, sheet.max_row + 1)]
    for platform in insights:
        assert any(isinstance(v, str) and v.startswith(platform + " - ") for v in values)
    linkedin_row = next(row for row in range(74, sheet.max_row + 1)
                        if sheet.cell(row, 2).value == "LinkedIn: exported post totals")
    assert linkedin_row > 80


def test_insights_indicate_when_a_platform_has_no_usable_metrics():
    data = add_keys(pd.DataFrame([{"client_id": "c", "platform": "TikTok",
                                   "record_type": "audience_demographic", "metric": "distribution", "value": 25}]))
    assert insights_by_platform(data)["TikTok"][0][0] == "More data needed"


def test_daily_engagement_is_not_calculated_from_different_dates():
    data = add_keys(pd.DataFrame([
        {"client_id": "c", "platform": "Facebook", "record_type": "daily_metric",
         "date": "2026-01-01", "metric": "impressions", "value": 100},
        {"client_id": "c", "platform": "Facebook", "record_type": "daily_metric",
         "date": "2026-01-02", "metric": "interactions", "value": 5},
    ]))
    assert "Daily engagement" not in dict(insights_by_platform(data)["Facebook"])
