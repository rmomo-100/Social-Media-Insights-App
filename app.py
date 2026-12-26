import os

import pandas as pd
import streamlit as st

from smd.dashboard import (COL, FOLL_LABEL, PLAT, REACH_LABEL, build_workbook, content_table, date_range,
                           linkedin_post_totals, platform_kpis)
from smd.insights import insights_by_platform
from smd.pipeline import run
from smd.store import LocalStore, SessionStore


def _secrets():
    try:
        return st.secrets if "gcp_service_account" in st.secrets else {}
    except Exception:
        return {}

st.set_page_config(page_title="Social Media Dashboard Builder", page_icon="📊", layout="wide")
st.markdown("""
<style>
.stApp { background: #f2f3f9; }
.block-container { padding-top: 1.5rem; max-width: 1500px; }
.dashboard-banner { background: #1b1a4b; color: white; border-radius: 14px;
    padding: 24px 30px; margin: 20px 0 24px; }
.dashboard-banner h2 { color: white; margin: 0; padding: 0; font-size: 1.8rem; }
.dashboard-banner p { color: #c9cce6; margin: 6px 0 0; }
.platform-title { font-weight: 750; font-size: 1.06rem; margin: 0 0 10px; }
.kpi-card { background: white; border: 1px solid #e1e4ef; border-radius: 12px;
    padding: 14px 10px; margin-bottom: 10px; text-align: center;
    box-shadow: 0 3px 12px rgba(27,26,75,.05); min-height: 92px; }
.kpi-label { font-size: .79rem; font-weight: 700; }
.kpi-value { color: #171b32; font-size: 1.65rem; line-height: 1.3; font-weight: 750; }
.kpi-detail { color: #70768d; font-size: .7rem; }
.insight-heading { color: #1b1a4b; font-weight: 700; font-size: 1.08rem; margin: 8px 0 2px; }
</style>
""", unsafe_allow_html=True)
st.title("Social Media Dashboard Builder")
st.caption("Drop your exports from TikTok, Facebook, Instagram, LinkedIn and YouTube (CSV, XLSX or ZIP). "
           "File names don't matter - files are recognised by their contents.")
# Public visitors never share data: uploads stay in their own browser session and nothing is written to disk.
# Set SMD_OWNER_MODE=1 only on a private copy, to get saved data, Client IDs and Google Sheets back.
OWNER_MODE = os.environ.get("SMD_OWNER_MODE", "").strip() == "1"
if not OWNER_MODE:
    st.info("Private to you: your files are used only to build your dashboard in this session. "
            "This app doesn't save them. Download your dashboard before you close or refresh this page.")
reset_clicked = st.button("Reset dashboard", help="Clear your data and the dashboard.")
if "reset_message" in st.session_state:
    st.success(st.session_state.pop("reset_message"))

with st.sidebar:
    st.header("Settings")
    client_id = "my"
    if OWNER_MODE:
        client_id = st.text_input("Client ID", value=os.environ.get("SMD_CLIENT", "default"),
                                  help="Keeps each client's data separate (white-label).").strip() or "default"
    year = st.number_input("TikTok export year (0 = auto)", 0, 2100, 0,
                           help="TikTok dates have no year. Auto assumes the newest date is the latest "
                                "one that isn't in the future.")
    use_sheet, sheet_id = False, ""
    if OWNER_MODE and "gcp_service_account" in _secrets():
        use_sheet = st.checkbox("Save master data to Google Sheet")
        if use_sheet:
            sheet_id = st.text_input("Google Sheet ID").strip()

store = LocalStore() if OWNER_MODE else SessionStore(st.session_state)
if use_sheet and sheet_id:
    from smd.sheets_sync import SheetsStore
    store = SheetsStore(sheet_id, dict(st.secrets["gcp_service_account"]))

target = (client_id, "Google Sheet" if use_sheet else "local storage", sheet_id.strip() if use_sheet else "")
if reset_clicked:
    if use_sheet and not sheet_id.strip():
        st.error("Enter a Google Sheet ID before resetting its data.")
        st.session_state.pop("reset_target", None)
    else:
        st.session_state["reset_target"] = target
if "reset_target" in st.session_state:
    if st.session_state["reset_target"] != target:
        st.session_state.pop("reset_target")
        st.warning("Reset canceled because the client or storage selection changed.")
    else:
        location = f"Google Sheet {sheet_id.strip()}" if use_sheet else "local storage"
        if OWNER_MODE:
            st.warning(f"Confirm reset: permanently delete saved data for client '{client_id}' from {location}, "
                       "and clear the current dashboard and uploaded files. This cannot be undone.")
        else:
            st.warning("Confirm reset: clear your dashboard and uploaded files. This cannot be undone.")
        confirm_col, cancel_col = st.columns(2)
        if confirm_col.button("Confirm reset", type="primary"):
            deleted = store.delete(client_id)
            st.session_state.pop("result", None)
            st.session_state.pop("reset_target", None)
            st.session_state["uploader_generation"] = st.session_state.get("uploader_generation", 0) + 1
            st.session_state["reset_message"] = (
                "Reset complete. Saved data, dashboard and uploaded files were cleared."
                if deleted and OWNER_MODE else "Reset complete. Your dashboard and uploaded files were cleared."
                if not OWNER_MODE else "Reset complete. No saved data was found; dashboard and uploaded files were cleared."
            )
            st.rerun()
        if cancel_col.button("Cancel"):
            st.session_state.pop("reset_target", None)
            st.rerun()

files = st.file_uploader("Drop all export files here", accept_multiple_files=True,
                         type=["csv", "tsv", "txt", "xlsx", "xls", "zip"],
                         key=f"uploads_{st.session_state.get('uploader_generation', 0)}")

if st.button("Build dashboard", type="primary", disabled=not files):
    if use_sheet and not sheet_id:
        st.error("Enter a Google Sheet ID before building the dashboard.")
    else:
        with st.spinner("Reading files..."):
            master, rep = run([(f.name, f.getvalue()) for f in files], client_id, store, end_year=int(year) or None)
        st.session_state["result"] = (master, rep, client_id)

if "result" in st.session_state:
    master, rep, cid = st.session_state["result"]
    (st.success if rep.ok else st.error)(rep.summary() if rep.ok else "No files were recognised.")
    c1, c2, c3 = st.columns(3)
    c1.metric("Rows added", rep.added)
    c2.metric("Rows updated", rep.updated)
    c3.metric("Rows skipped (already stored)", rep.skipped)
    for a in rep.assumptions:
        st.info(a)
    for w in rep.warnings:
        st.warning(w)
    if rep.unrecognised:
        st.error("Not recognised: " + ", ".join(rep.unrecognised))
    if rep.detected:
        with st.expander("Files detected", expanded=True):
            st.dataframe(pd.DataFrame(rep.detected, columns=["File", "Detected as", "Platform", "Rows"]),
                         hide_index=True, use_container_width=True)

    if not master.empty:
        content = content_table(master)
        kpi = platform_kpis(master, content)
        lo, hi = date_range(master)
        date_text = f"{lo:%b %d, %Y} – {hi:%b %d, %Y}" if lo is not None else "Dates unavailable"
        st.markdown(
            '<div class="dashboard-banner"><h2>Social Media Organic Performance</h2>'
            f'<p>Available date range: {date_text} &nbsp;·&nbsp; Individual platform periods may differ</p></div>',
            unsafe_allow_html=True,
        )
        cols = st.columns(len(PLAT))
        for col, p in zip(cols, PLAT):
            k = kpi[p]
            col.markdown(f"<div class='platform-title' style='color:#{COL[p]}'>{p}</div>",
                         unsafe_allow_html=True)
            fmt = lambda v: "n/a" if v is None else f"{v:,.0f}"
            rate = "n/a" if k["inter"] is None or not k["reach"] else f"{k['inter'] / k['reach']:.2%}"
            follower_label = FOLL_LABEL[p]
            if p == "Facebook" and k["followers"] is not None:
                snapshots = master[(master.platform == p) & (master.metric == "followers")]
                if snapshots.empty:
                    follower_label = "Net follows"
            for label, value, detail in (
                (follower_label, fmt(k["followers"]), ""),
                (REACH_LABEL[p], fmt(k["reach"]), ""),
                ("Interactions", fmt(k["inter"]), ""),
                ("Engagement rate", rate, "Interactions / reported reach"),
            ):
                col.markdown(
                    f"<div class='kpi-card'><div class='kpi-label' style='color:#{COL[p]}'>{label}</div>"
                    f"<div class='kpi-value'>{value}</div><div class='kpi-detail'>{detail}</div></div>",
                    unsafe_allow_html=True,
                )

        linkedin_posts = linkedin_post_totals(master)
        if linkedin_posts is not None:
            st.subheader("LinkedIn: exported post totals")
            st.caption(
                f"Totals for {linkedin_posts['posts']} exported posts; their reporting period is not specified. "
                "These are separate from the account-period cards above. Interactions sum available reactions, "
                "comments, reposts, saves and sends."
            )
            post_impressions = linkedin_posts["impressions"]
            post_interactions = linkedin_posts["interactions"]
            post_rate = f"{linkedin_posts['rate']:.2%}" if linkedin_posts["rate"] is not None else "n/a"
            post_cols = st.columns(3)
            for col, label, value in zip(
                post_cols, ("Post impressions", "Post interactions", "Post engagement rate"),
                (fmt(post_impressions), fmt(post_interactions), post_rate),
            ):
                col.markdown(
                    f"<div class='kpi-card'><div class='kpi-label' style='color:#{COL['LinkedIn']}'>{label}</div>"
                    f"<div class='kpi-value'>{value}</div></div>",
                    unsafe_allow_html=True,
                )

        st.subheader("Performance over time")
        daily = master[(master.record_type == "daily_metric") & master.metric.isin(["views", "impressions"])].copy()
        daily["date"] = pd.to_datetime(daily["date"], errors="coerce")
        daily["value"] = pd.to_numeric(daily["value"], errors="coerce")
        daily = daily.dropna(subset=["date", "value"])
        if daily.empty:
            st.caption("Upload daily views or impressions to show a trend.")
        else:
            parts = []
            for p in PLAT:
                platform_daily = daily[daily.platform == p]
                metric = next((name for name in ("views", "impressions")
                               if (platform_daily.metric == name).any()), None)
                if metric:
                    series = platform_daily[platform_daily.metric == metric].copy()
                    series["series"] = f"{p} · {metric}"
                    parts.append(series)
            if not parts:
                st.caption("Upload daily views or impressions for a recognized platform to show a trend.")
            else:
                trend = pd.concat(parts)
                trend["month"] = trend["date"].dt.to_period("M").dt.to_timestamp()
                trend = trend.groupby(["month", "series"], as_index=False)["value"].sum()
                st.line_chart(trend, x="month", y="value", color="series")
                st.caption("Monthly totals from the daily exports. Metrics and date coverage differ by platform.")

        if not content.empty:
            st.subheader("Best-performing content")
            top = content.assign(score=content.views + 10 * content.eng + 20 * content.clicks).nlargest(10, "score")
            st.caption("Ranked by views + 10 × engagement + 20 × estimated clicks. Leads and sales can be "
                       "entered in the downloaded workbook.")
            top = top.reset_index(drop=True)
            top.index = top.index + 1
            top.index.name = "Rank"
            st.dataframe(top[["platform", "ctitle", "topic", "ctype", "pubd", "views", "eng", "clicks"]]
                         .rename(columns=dict(ctitle="Title", topic="Topic", ctype="Type", pubd="Published",
                                              views="Views", eng="Engagement", clicks="Clicks",
                                              platform="Platform")),
                         use_container_width=True)
        st.subheader("Key Insights & Strategic Recommendations")
        insights = insights_by_platform(master)
        if insights:
            st.caption("Based on each platform's available exports. Reporting periods differ; "
                       "recommendations are ideas to test, not guarantees.")
            for platform, entries in insights.items():
                st.markdown(f"#### {platform}")
                for heading, text in entries:
                    st.markdown(f"**{heading}**")
                    st.write(text)
        else:
            st.info("Upload recognized social media exports to unlock data-driven insights.")
        d1, d2 = st.columns(2)
        d1.download_button("Download dashboard (.xlsx - open in Google Sheets)", build_workbook(master, cid),
                           file_name=f"{cid}_social_dashboard.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        d2.download_button("Download master data (.csv)", master.to_csv(index=False).encode(),
                           file_name=f"{cid}_master_data.csv", mime="text/csv")
