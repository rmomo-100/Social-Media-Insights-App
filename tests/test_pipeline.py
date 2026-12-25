import datetime as dt
import io
import zipfile

import pandas as pd

from smd.pipeline import run
from smd.store import LocalStore

TODAY = dt.date(2026, 12, 14)

TIKTOK = "Date,Video Views,Profile Views,Likes,Comments,Shares\nDecember 30,10,2,3,1,0\nJanuary 1,20,4,5,2,1\nJanuary 2,30,1,6,0,0\n"
FOLLOW = "Date,Followers,Difference in followers from previous day\nJanuary 1,100,2\nJanuary 2,103,3\n"
FACEBOOK = "sep=,\nDate,Views,Viewers,Interactions,Impressions\n2026-09-04,5,4,1,6\n2026-09-05,7,5,2,8\n"
INSTA = ('Post ID,Account username,Description,Duration (sec),Publish time,Permalink,Post type,Views,Reach,Likes,Comments\n'
         '111,me,"Line one\nline two",0,2026-10-14 08:06,https://x/p/1,IG image,50,40,5,1\n')
YT = ("Content,Video title,Video publish time,Duration,Views,Watch time (hours),Subscribers,Impressions,"
      "Impressions click-through rate (%)\nTotal,,,,9,1,1,100,2\nabcdefghijk,Prayer 101,2025-03-18,450,9,1.0,1,100,2.0\n")


def files(**kw):
    return [(n, v.encode() if isinstance(v, str) else v) for n, v in kw.items()]


def test_detects_by_content_and_reports_missing(tmp_path):
    store = LocalStore(str(tmp_path))
    master, rep = run(
        [("a.csv", TIKTOK.encode()), ("b.csv", FACEBOOK.encode()), ("c.csv", YT.encode()),
         ("d.csv", INSTA.encode()), ("junk.csv", b"foo,bar\n1,2\n")], "c1", store, today=TODAY)
    assert rep.platforms_found == ["Facebook", "Instagram", "TikTok", "YouTube"]
    assert rep.summary() == "Found Facebook, Instagram, TikTok, YouTube. No LinkedIn file."
    assert rep.unrecognised == ["junk.csv"]
    assert set(master.client_id) == {"c1"}


def test_tiktok_year_inferred_across_new_year(tmp_path):
    master, _ = run([("t.csv", TIKTOK.encode())], "c1", LocalStore(str(tmp_path)), today=TODAY)
    dates = sorted(master[master.metric == "views"].date)
    assert dates == ["2025-12-30", "2026-01-01", "2026-01-02"]
    _, rep = run([("t.csv", TIKTOK.encode())], "c2", LocalStore(str(tmp_path)), end_year=2024, today=TODAY)
    assert rep.assumptions == []


def test_reupload_is_idempotent_and_updates_changed_values(tmp_path):
    store = LocalStore(str(tmp_path))
    m1, r1 = run([("t.csv", TIKTOK.encode())], "c1", store, today=TODAY)
    m2, r2 = run([("t.csv", TIKTOK.encode())], "c1", store, today=TODAY)
    assert r1.added == len(m1) and (r2.added, r2.updated, r2.skipped) == (0, 0, len(m1))
    changed = TIKTOK.replace("20,4,5,2,1", "99,4,5,2,1")
    m3, r3 = run([("t.csv", changed.encode())], "c1", store, today=TODAY)
    assert (r3.added, r3.updated) == (0, 1) and len(m3) == len(m1)
    assert store.load("c1").shape[0] == len(m1)


def test_zip_and_instagram_multiline_and_dashboard_builds(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Table data.csv", YT)
    master, rep = run([("yt.zip", buf.getvalue()), ("i.csv", INSTA.encode()), ("f.csv", FOLLOW.encode())], "c1",
                      LocalStore(str(tmp_path)), today=TODAY)
    assert {"YouTube", "Instagram", "TikTok"} == set(master.platform)
    assert master[(master.platform == "Instagram") & (master.metric == "views")].content_title.iloc[0] == "Line one\nline two"
    from smd.dashboard import build_workbook
    assert build_workbook(master, "c1")[:2] == b"PK"
