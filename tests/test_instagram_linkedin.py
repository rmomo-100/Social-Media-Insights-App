import io
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from smd.dashboard import build_workbook, content_table, linkedin_post_totals, platform_kpis
from smd.pipeline import Report, run
from smd.store import LocalStore


INSTAGRAM = """section,record_id,record_timestamp,caption,media_file,metric,breakdown_value,value,unit,comparison_period,period_start,period_end,raw_text
audience_insights,,,,,Followers,,532,count,,2026-09-03,2026-12-01,
audience_insights,,,,,Followers Delta,,0.9,percent,prior,2026-09-03,2026-12-01,
profiles_reached,,,,,Followers,,36,percent,,2026-09-03,2026-12-01,
profiles_reached,,,,,Impressions,,977,count,,2026-09-03,2026-12-01,
content_interactions,,,,,Content Interactions,,78,count,,2026-09-03,2026-12-01,
audience_insights,,,,,Follower Percentage by City,Accra,51.9,percent,,2026-09-03,2026-12-01,
posts,post_1,2026-10-14 08:06,Hello,18118408771967135.heic,Impressions,,432,count,,,,
posts,post_1,2026-10-14 08:06,Hello,18118408771967135.heic,Likes,,61,count,,,,
"""


def linkedin_workbook(demographic_header="Top Demographics"):
    sheets = {
        "DISCOVERY": [["Overall Performance", "11/24/2026 - 11/30/2026"], ["Impressions", 0],
                      ["Members reached", 0]],
        "ENGAGEMENT": [["Date", "Impressions", "Engagements"], ["11/24/2026", 0, 0]],
        "FOLLOWERS": [["Total followers on 11/30/2026", 115], ["Date", "New followers"], ["11/24/2026", 0]],
        "MOST RECENT POSTS": [["Post URL", "Post Publish Date", "Post type", "Impressions", "Reactions"],
                              ["https://www.linkedin.com/posts/example-share-7494432662812565504-abc",
                               "8/20/2026", "Text", 114, 2]],
        "AUDIENCE DEMOGRAPHICS": [[demographic_header, "Value", "Percentage"], ["Location", "Example", "16%"]],
    }
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer, sheet_name=name, header=False, index=False)
    return buffer.getvalue()


def test_combined_instagram_and_linkedin_import_and_reupload(tmp_path):
    files = [("renamed.csv", INSTAGRAM.encode()), ("renamed.xlsx", linkedin_workbook())]
    store = LocalStore(str(tmp_path))
    data, report = run(files, "client", store)
    assert not report.warnings
    assert report.platforms_found == ["Instagram", "LinkedIn"]
    kpi = platform_kpis(data, content_table(data))
    assert kpi["Instagram"] == {"followers": 532, "reach": 977, "inter": 78}
    assert kpi["LinkedIn"] == {"followers": 115, "reach": 0, "inter": 0}
    assert (data["content_id"] == "18118408771967135").any()
    demo = data[(data.platform == "LinkedIn") & (data.record_type == "audience_demographic")]
    assert demo.iloc[0]["dimension"] == "location"
    assert demo.iloc[0]["value"] == 16
    discovery = data[(data.platform == "LinkedIn") & (data.record_type == "period_summary")]
    assert set(discovery.period_end) == {"2026-11-30"}
    again, report2 = run(files, "client", store)
    assert len(again) == len(data)
    assert (report2.added, report2.updated, report2.skipped) == (0, 0, len(data))


def test_unrecognized_linkedin_demographic_header_does_not_discard_other_sections(tmp_path):
    data, report = run([("data.xlsx", linkedin_workbook("Unexpected"))], "client", LocalStore(str(tmp_path)))
    assert report.platforms_found == ["LinkedIn"]
    assert any("demographics" in warning.lower() for warning in report.warnings)
    assert (data.metric == "followers").any()


def test_latest_instagram_period_is_displayed_after_reupload(tmp_path):
    store = LocalStore(str(tmp_path))
    run([("first.csv", INSTAGRAM.encode())], "client", store)
    newer = INSTAGRAM.replace("2026-12-01", "2027-01-01").replace(",532,count", ",600,count")
    data, _ = run([("second.csv", newer.encode())], "client", store)
    assert platform_kpis(data, content_table(data))["Instagram"]["followers"] == 600


def test_linkedin_post_totals_are_separate_and_in_workbook(tmp_path):
    data, _ = run([("data.xlsx", linkedin_workbook())], "client", LocalStore(str(tmp_path)))
    totals = linkedin_post_totals(data)
    assert totals == {"posts": 1, "impressions": 114, "interactions": 2, "rate": 2 / 114}
    assert platform_kpis(data, content_table(data))["LinkedIn"]["reach"] == 0
    dash = load_workbook(io.BytesIO(build_workbook(data)))["Dashboard"]
    assert dash["B80"].value == "LinkedIn: exported post totals"
    assert dash["B83"].value == 114
    assert dash["F83"].value == 2
    assert dash["J83"].value == pytest.approx(2 / 114)


def test_linkedin_post_rate_is_unavailable_for_different_post_sets(tmp_path):
    data, _ = run([("data.xlsx", linkedin_workbook())], "client", LocalStore(str(tmp_path)))
    data = data[~((data.record_type == "content_item") & (data.metric == "reactions"))]
    totals = linkedin_post_totals(data)
    assert totals["impressions"] == 114
    assert totals["interactions"] is None
    assert totals["rate"] is None


def test_linkedin_post_totals_render_in_app(tmp_path):
    from streamlit.testing.v1 import AppTest

    data, _ = run([("data.xlsx", linkedin_workbook())], "client", LocalStore(str(tmp_path)))
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "app.py")
    app.session_state["result"] = (
        data, Report(detected=[("data.xlsx", "test", "LinkedIn", len(data))], platforms_found=["LinkedIn"]), "client"
    )
    app.run(timeout=30)
    assert not app.exception
    assert any("LinkedIn: exported post totals" in x.value for x in app.subheader)
    assert any("Post impressions" in x.value and "114" in x.value for x in app.markdown)
