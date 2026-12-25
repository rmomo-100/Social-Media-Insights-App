"""Dashboard model (KPIs, content ranking) and the Excel/Google-Sheets workbook built from master data."""
import io
import re

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.chart.series import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L

from smd.insights import insights_by_platform

PLAT = ["Facebook", "Instagram", "LinkedIn", "TikTok", "YouTube"]
COL = {"Facebook": "3B78D8", "Instagram": "C13584", "LinkedIn": "2E7DB8", "TikTok": "2AA198", "YouTube": "D62828"}
NAVY, BG, GRID = "1B1A4B", "F2F3F9", "BFC3D9"
REACH_LABEL = {"Facebook": "Impressions", "Instagram": "Impressions", "LinkedIn": "Impressions",
               "TikTok": "Views", "YouTube": "Views"}
INTER_LABEL = {"Facebook": "(reactions, comments, shares)", "Instagram": "(likes, comments, shares, saves)",
               "LinkedIn": "(reactions, comments, reposts)", "TikTok": "(likes, comments, shares)",
               "YouTube": "(not in YouTube export)"}
FOLL_LABEL = {"Facebook": "Followers", "Instagram": "Followers", "LinkedIn": "Followers",
              "TikTok": "Followers", "YouTube": "Subscribers gained"}
ENG_METRICS = ["likes", "comments", "shares", "saves", "reactions", "reposts", "replies", "sends",
               "subscribers_gained"]
TOPIC_RULES = [("pray", "Prayer"), ("temptation", "Spiritual Growth"), ("fear|anxiety|depress", "Mental Wellness"),
               ("god", "Faith & Hearing God"), ("faith", "Faith"), ("bible", "Bible Study"),
               ("graham|preacher|history", "Faith History"), ("marriage|dating|relationship", "Relationships"),
               ("purpose", "Purpose"), ("training|bonus|welcome|testimonial|webinar|course", "Training / Course"),
               ("giveaway|website|funnel|design", "Web Design & Promo"), ("thank|gratitude", "Gratitude"),
               ("businessintelligence|dataanalytics|analytics", "Data & AI")]


def _topic(text):
    t = (text or "").lower()
    for pat, name in TOPIC_RULES:
        if re.search(pat, t):
            return name
    return "General"


def _series(m, platform, metric, rtype="daily_metric"):
    s = m[(m.platform == platform) & (m.record_type == rtype) & (m.metric == metric)]
    return s


def content_table(m: pd.DataFrame) -> pd.DataFrame:
    ci = m[m.record_type == "content_item"]
    cols = ["platform", "content_id", "ctitle", "topic", "ctype", "pubd", "views", "eng", "clicks", "url"]
    if ci.empty:
        return pd.DataFrame(columns=cols)
    piv = ci.pivot_table(index=["platform", "content_id"], columns="metric", values="value", aggfunc="sum")
    for k in ["views", "impressions", "reach", "profile_views", "thumbnail_impressions", "thumbnail_ctr"] + ENG_METRICS:
        if k not in piv:
            piv[k] = 0.0
    piv = piv.fillna(0.0)
    meta = ci.groupby(["platform", "content_id"]).agg(
        ctype=("content_type", "first"), title=("content_title", "first"),
        url=("content_url", "first"), pub=("content_published_at", "first"))
    c = meta.join(piv).reset_index()
    c["views"] = c.views.where(c.views > 0, c.impressions.where(c.impressions > 0, c.reach))
    c["eng"] = c[ENG_METRICS].sum(axis=1)
    c["clicks"] = (c.profile_views + c.thumbnail_ctr * c.thumbnail_impressions / 100).round(0)
    c["pubd"] = pd.to_datetime(c.pub, errors="coerce", format="mixed")
    c["ctype"] = c.ctype.fillna("post").str.title()

    def name(r):
        if isinstance(r.title, str) and r.title.strip():
            return r.title.strip()
        return f"{r.platform} {r.ctype} {r.pub if isinstance(r.pub, str) else r.content_id}".strip()

    c["ctitle"] = c.apply(name, axis=1)
    c["topic"] = [_topic(f"{t or ''} {u or ''}") for t, u in zip(c.title, c.url)]
    return c.sort_values("views", ascending=False).reset_index(drop=True)[cols]


def platform_kpis(m: pd.DataFrame, content: pd.DataFrame) -> dict:
    """Per platform: followers, reach (impressions or views), interactions. None when the data is absent."""
    out = {}
    for p in PLAT:
        pm = m[m.platform == p]
        cp = content[content.platform == p] if not content.empty else content
        k = {"followers": None, "reach": None, "inter": None}
        snap = pm[(pm.record_type == "daily_snapshot") & (pm.metric == "followers")].sort_values("date")
        ps = lambda metric: pm[(pm.record_type == "period_summary") & (pm.metric == metric)].sort_values(
            "period_end", ascending=False, na_position="last").value
        if not snap.empty:
            k["followers"] = float(snap.value.iloc[-1])
        elif not ps("followers").empty:
            k["followers"] = float(ps("followers").iloc[0])
        elif not _series(pm, p, "net_follows").empty:
            k["followers"] = float(_series(pm, p, "net_follows").value.sum())
        elif p == "YouTube":
            subscribers = pm[(pm.record_type == "content_item") & (pm.metric == "subscribers_gained")].value
            if not subscribers.empty:
                k["followers"] = float(subscribers.sum())
        daily = lambda metric: pm[(pm.record_type == "daily_metric") & (pm.metric == metric)].value
        pref = ("views", "impressions") if p in ("TikTok", "YouTube") else ("impressions", "views")
        if not ps("impressions").empty:
            k["reach"] = float(ps("impressions").iloc[0])
        else:
            for metric in pref:
                if not daily(metric).empty and daily(metric).sum() > 0:
                    k["reach"] = float(daily(metric).sum())
                    break
        if k["reach"] is None and not cp.empty:
            k["reach"] = float(cp.views.sum())
        if not ps("interactions").empty:
            k["inter"] = float(ps("interactions").iloc[0])
        elif not daily("interactions").empty:
            k["inter"] = float(daily("interactions").sum())
        elif not daily("engagements").empty:
            k["inter"] = float(daily("engagements").sum())
        elif any(not daily(x).empty for x in ("likes", "comments", "shares", "reactions")):
            k["inter"] = float(sum(daily(x).sum() for x in ("likes", "comments", "shares", "reactions")))
        elif not cp.empty and p != "YouTube":
            k["inter"] = float(cp.eng.sum())
        out[p] = k
    return out


def date_range(m):
    d = pd.to_datetime(m.date, errors="coerce").dropna()
    if d.empty:
        d = pd.to_datetime(m.content_published_at, errors="coerce", format="mixed").dropna()
    return (d.min(), d.max()) if not d.empty else (None, None)


def linkedin_post_totals(master: pd.DataFrame) -> dict | None:
    """Summarize exported post metrics separately from LinkedIn's account-period analytics."""
    posts = master[(master.platform == "LinkedIn") & (master.record_type == "content_item")]
    if posts.empty:
        return None
    metrics = posts[posts.metric.isin(["impressions", "reactions", "comments", "reposts", "saves", "sends"])].copy()
    metrics["value"] = pd.to_numeric(metrics["value"], errors="coerce")
    metrics = metrics.dropna(subset=["content_id", "value"])
    if metrics.empty:
        return None
    impressions = metrics[metrics.metric == "impressions"]
    interactions = metrics[metrics.metric.isin(["reactions", "comments", "reposts", "saves", "sends"])]
    impression_sum = float(impressions["value"].sum()) if not impressions.empty else None
    interaction_sum = float(interactions["value"].sum()) if not interactions.empty else None
    same_posts = set(impressions["content_id"]) == set(interactions["content_id"])
    return {
        "posts": int(posts["content_id"].nunique()),
        "impressions": impression_sum,
        "interactions": interaction_sum,
        "rate": interaction_sum / impression_sum if same_posts and impression_sum and interaction_sum is not None
        else None,
    }


def build_workbook(master: pd.DataFrame, client_id: str = "") -> bytes:
    m = master.copy()
    c = content_table(m)
    kpi = platform_kpis(m, c)
    return _render(m, c, kpi, client_id, insights_by_platform(m), linkedin_post_totals(m))


# ---------------- rendering ----------------
F = "Arial"
thin = Side(style="thin", color=GRID)
box = Border(left=thin, right=thin, top=thin, bottom=thin)
center = Alignment(horizontal="center", vertical="center", wrap_text=True)


def fill(h):
    return PatternFill("solid", fgColor=h)


def _render(m, c, kpi, client_id, insights, linkedin_posts):
    wb = Workbook()
    dash = wb.active
    dash.title = "Dashboard"
    cont = wb.create_sheet("Content Performance")
    data = wb.create_sheet("Data")
    daily = wb.create_sheet("Daily Data")

    dm = m[m.record_type == "daily_metric"].copy()
    dm["date"] = pd.to_datetime(dm.date, errors="coerce")
    dm = dm.dropna(subset=["date"]).sort_values(["platform", "date"])
    daily.append(["Platform", "Date", "Metric", "Value"])
    for r in dm.itertuples():
        daily.append([r.platform, r.date.to_pydatetime(), r.metric, r.value])
    for cell in daily[1]:
        cell.font = Font(bold=True, color="FFFFFF", name=F)
        cell.fill = fill(NAVY)
    for rw in daily.iter_rows(min_row=2, min_col=2, max_col=2):
        rw[0].number_format = "yyyy-mm-dd"
    daily.freeze_panes = "A2"
    nd = max(daily.max_row, 2)

    # --- Data sheet
    data["A1"] = "Platform KPI summary (feeds Dashboard)"
    data["A1"].font = Font(bold=True, size=13, name=F)
    for j, h in enumerate(["Platform", "Followers / Subs", "Impressions / Views", "Interactions", "Engagement rate"], 1):
        x = data.cell(3, j, h)
        x.font = Font(bold=True, color="FFFFFF", name=F)
        x.fill = fill(NAVY)
        x.alignment = center
    for i, p in enumerate(PLAT):
        r, k = 4 + i, kpi[p]
        data.cell(r, 1, p)
        for j, key in ((2, "followers"), (3, "reach"), (4, "inter")):
            data.cell(r, j, k[key] if k[key] is not None else "n/a").number_format = "#,##0"
        data.cell(r, 5, f'=IFERROR(D{r}/C{r},"n/a")').number_format = "0.00%"
    series = []
    for p in PLAT:
        s = dm[dm.platform == p]
        for met in ("views", "impressions"):
            if (s.metric == met).any() and s[s.metric == met].value.sum() > 0:
                series.append((p, met))
                break
    data["A10"] = "Monthly views / impressions (live SUMIFS on 'Daily Data')"
    data["A10"].font = Font(bold=True, size=13, name=F)
    data["A12"] = "Month"
    last_m = 12
    if series and not dm.empty:
        for j, (p, _) in enumerate(series, 2):
            data.cell(12, j, p)
        for j in range(1, len(series) + 2):
            x = data.cell(12, j)
            x.font = Font(bold=True, color="FFFFFF", name=F)
            x.fill = fill(NAVY)
        months = pd.period_range(dm.date.min(), dm.date.max(), freq="M")
        for i, mth in enumerate(months):
            r = 13 + i
            data.cell(r, 1, mth.start_time.to_pydatetime()).number_format = "mmm yyyy"
            for j, (p, met) in enumerate(series, 2):
                data.cell(r, j, (
                    f"=SUMIFS('Daily Data'!$D$2:$D${nd},'Daily Data'!$A$2:$A${nd},\"{p}\","
                    f"'Daily Data'!$C$2:$C${nd},\"{met}\",'Daily Data'!$B$2:$B${nd},\">=\"&$A{r},"
                    f"'Daily Data'!$B$2:$B${nd},\"<\"&EDATE($A{r},1))")).number_format = "#,##0"
        last_m = 13 + len(months) - 1
    for i, w in enumerate([22, 18, 20, 16, 16, 16], 1):
        data.column_dimensions[L(i)].width = w

    # --- Content sheet
    n = len(c)
    cont.merge_cells("A1:N1")
    cont["A1"] = "Content Performance"
    cont["A1"].font = Font(bold=True, size=18, color="FFFFFF", name=F)
    cont["A1"].fill = fill(NAVY)
    cont["A1"].alignment = Alignment(horizontal="center", vertical="center")
    cont.row_dimensions[1].height = 36
    cont.merge_cells("A2:N2")
    cont["A2"] = ("Leads and Sales are not in social exports - type them into the yellow columns and Score / Rank "
                  "update automatically. Score = Views + 10xEngagement + 20xClicks + 100xLeads + 10xSales($). "
                  "Clicks = profile visits or thumbnail clicks.")
    cont["A2"].font = Font(italic=True, size=9, name=F)
    cont["A2"].alignment = Alignment(wrap_text=True, vertical="center")
    cont.row_dimensions[2].height = 30
    HR = 4
    heads = ["Rank", "Platform", "Content Title", "Topic", "Content Type", "Date Published", "Views", "Engagement",
             "Engagement Rate", "Clicks", "Leads", "Sales ($)", "Score", "Link"]
    for j, h in enumerate(heads, 1):
        x = cont.cell(HR, j, h)
        x.font = Font(bold=True, color="FFFFFF", name=F)
        x.fill = fill(NAVY)
        x.alignment = center
        x.border = box
    r0 = HR + 1
    for i, row in c.iterrows():
        r = r0 + i
        vals = [None, row.platform, row.ctitle, row.topic, row.ctype,
                row.pubd.to_pydatetime() if pd.notna(row.pubd) else "n/a", row.views, row.eng,
                f"=IFERROR(H{r}/G{r},0)", row.clicks, 0, 0,
                f"=G{r}+10*H{r}+20*J{r}+100*K{r}+10*L{r}+ROW()/100000",
                row.url if isinstance(row.url, str) else ""]
        for j, v in enumerate(vals, 1):
            x = cont.cell(r, j, v)
            x.font = Font(name=F, size=10)
            x.border = box
            x.alignment = Alignment(vertical="center", wrap_text=(j == 3))
        cont.cell(r, 1, f"=RANK(M{r},$M${r0}:$M${r0 + n - 1})").alignment = center
        cont.cell(r, 1).font = Font(bold=True, name=F)
        cont.cell(r, 2).font = Font(bold=True, color=COL.get(row.platform, "000000"), name=F)
        cont.cell(r, 6).number_format = "mmm d, yyyy"
        cont.cell(r, 9).number_format = "0.0%"
        cont.cell(r, 12).number_format = "$#,##0.00"
        cont.cell(r, 13).number_format = "#,##0.0"
        for j in (11, 12):
            cont.cell(r, j).fill = fill("FFF8DC")
        if i % 2:
            for j in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14):
                cont.cell(r, j).fill = fill("F7F8FC")
    rN = max(r0 + n - 1, r0)
    for i, w in enumerate([7, 12, 48, 20, 13, 16, 10, 12, 12, 9, 9, 12, 11, 40], 1):
        cont.column_dimensions[L(i)].width = w
    cont.freeze_panes = cont.cell(r0, 4)
    cont.auto_filter.ref = f"A{HR}:N{rN}"

    # --- Dashboard
    dash.sheet_view.showGridLines = False
    dash.sheet_properties.tabColor = NAVY
    dash.column_dimensions["A"].width = 2
    card_cols, col = [], 2
    for _ in PLAT:
        card_cols.append((col, col + 1))
        dash.column_dimensions[L(col)].width = 13
        dash.column_dimensions[L(col + 1)].width = 13
        dash.column_dimensions[L(col + 2)].width = 3
        col += 3
    last_col = card_cols[-1][1]
    for r in range(1, 70):
        for cc in range(1, last_col + 2):
            dash.cell(r, cc).fill = fill(NAVY if r <= 3 else BG)
    dash.merge_cells(start_row=1, start_column=2, end_row=3, end_column=last_col - 5)
    dash["B1"] = "Social Media Organic Performance"
    dash["B1"].font = Font(bold=True, size=24, color="FFFFFF", name=F)
    dash["B1"].alignment = center
    dash.merge_cells(start_row=1, start_column=last_col - 4, end_row=1, end_column=last_col)
    dash.cell(1, last_col - 4, "Date range").font = Font(bold=True, size=11, color="FFFFFF", name=F)
    dash.cell(1, last_col - 4).alignment = center
    dash.merge_cells(start_row=2, start_column=last_col - 4, end_row=3, end_column=last_col)
    lo, hi = date_range(m)
    dash.cell(2, last_col - 4, f"{lo:%m/%d/%Y} - {hi:%m/%d/%Y}" if lo is not None else "")
    dash.cell(2, last_col - 4).font = Font(size=10, color="FFFFFF", name=F)
    dash.cell(2, last_col - 4).alignment = center
    for r in (1, 2, 3):
        dash.row_dimensions[r].height = 22
    rows = {"fol": 7, "reach": 10, "inter": 13, "eng": 16}
    for i, p in enumerate(PLAT):
        c1, c2 = card_cols[i]
        color = COL[p]
        dash.merge_cells(start_row=5, start_column=c1, end_row=5, end_column=c2)
        dash.cell(5, c1, p).font = Font(bold=True, size=14, color=color, name=F)
        dash.cell(5, c1).alignment = center
        dr = 4 + i
        specs = [("fol", FOLL_LABEL[p], "", f"=Data!B{dr}", "#,##0"),
                 ("reach", REACH_LABEL[p], "", f"=Data!C{dr}", "#,##0"),
                 ("inter", "Interactions", INTER_LABEL[p], f"=Data!D{dr}", "#,##0"),
                 ("eng", "Engagement rate", "(Interactions / " + ("Views)" if p == "TikTok" else "Impressions)"),
                  f"=Data!E{dr}", "0.00%")]
        for key, lab, sub, f, nf in specs:
            r = rows[key]
            for rr in (r, r + 1):
                dash.merge_cells(start_row=rr, start_column=c1, end_row=rr, end_column=c2)
            dash.row_dimensions[r].height = 30 if sub else 20
            dash.row_dimensions[r + 1].height = 34
            t = dash.cell(r, c1, lab if not sub else f"{lab}\n{sub}")
            t.font = Font(bold=True, size=10, color=color, name=F)
            t.alignment = center
            v = dash.cell(r + 1, c1, f)
            v.font = Font(bold=True, size=22, name=F)
            v.alignment = center
            v.number_format = nf
            for rr in (r, r + 1):
                for cc in (c1, c2):
                    cell = dash.cell(rr, cc)
                    cell.fill = fill("FFFFFF")
                    cell.border = Border(left=thin if cc == c1 else None, right=thin if cc == c2 else None,
                                         top=thin if rr == r else None, bottom=thin if rr == r + 1 else None)
    for r in (4, 6, 9, 12, 15, 18):
        dash.row_dimensions[r].height = 10

    if series and last_m > 13:
        line = LineChart()
        line.title, line.height, line.width = "Monthly views / impressions by platform", 8.5, 22
        line.add_data(Reference(data, min_col=2, max_col=1 + len(series), min_row=12, max_row=last_m),
                      titles_from_data=True)
        line.set_categories(Reference(data, min_col=1, min_row=13, max_row=last_m))
        line.x_axis.number_format = "mmm yy"
        line.x_axis.delete = line.y_axis.delete = False
        for s, (p, _) in zip(line.series, series):
            s.graphicalProperties.line.solidFill = COL[p]
            s.graphicalProperties.line.width = 28000
            s.smooth = False
        dash.add_chart(line, "B20")
    pie = PieChart()
    pie.title, pie.height, pie.width = "Followers / subscribers by platform", 8.5, 14
    pie.add_data(Reference(data, min_col=2, min_row=4, max_row=8), titles_from_data=False)
    pie.set_categories(Reference(data, min_col=1, min_row=4, max_row=8))
    for idx, p in enumerate(PLAT):
        pt = DataPoint(idx=idx)
        pt.graphicalProperties.solidFill = COL[p]
        pie.series[0].dPt.append(pt)
    dash.add_chart(pie, "K20")

    T = 38
    dash.merge_cells(start_row=T, start_column=2, end_row=T, end_column=last_col)
    dash.cell(T, 2, "Best-performing content ranking (Top 10)").font = Font(bold=True, size=14, color=NAVY, name=F)
    th = [("Rank", 2, 2), ("Platform", 3, 3), ("Content title", 4, 8), ("Topic", 9, 10), ("Published", 11, 11),
          ("Views", 12, 12), ("Engagement", 13, 13), ("Score", 14, 14)]
    src = {"Platform": "B", "Content title": "C", "Topic": "D", "Published": "F", "Views": "G",
           "Engagement": "H", "Score": "M"}
    rng = lambda col: f"'Content Performance'!${col}${r0}:${col}${rN}"
    for lab, a, b in th:
        if b > a:
            dash.merge_cells(start_row=T + 1, start_column=a, end_row=T + 1, end_column=b)
        x = dash.cell(T + 1, a, lab)
        x.font = Font(bold=True, color="FFFFFF", name=F)
        x.alignment = center
        for cc in range(a, b + 1):
            dash.cell(T + 1, cc).fill = fill(NAVY)
    for k in range(10):
        r = T + 2 + k
        dash.cell(r, 2, k + 1).alignment = center
        for lab, a, b in th[1:]:
            if b > a:
                dash.merge_cells(start_row=r, start_column=a, end_row=r, end_column=b)
            x = dash.cell(r, a, f'=IFERROR(INDEX({rng(src[lab])},MATCH($B{r},{rng("A")},0)),"")')
            x.alignment = Alignment(horizontal="left" if lab in ("Content title", "Topic") else "center",
                                    vertical="center", shrink_to_fit=True)
            if lab == "Published":
                x.number_format = "mmm d, yyyy"
            if lab in ("Views", "Engagement", "Score"):
                x.number_format = "#,##0"
        for cc in range(2, 15):
            cell = dash.cell(r, cc)
            cell.fill = fill("FFFFFF" if k % 2 == 0 else "E9EBF6")
            cell.font = Font(name=F, size=10, bold=(cc == 2))
        dash.row_dimensions[r].height = 20
    if n:
        bar = BarChart()
        bar.type = "bar"
        bar.title, bar.width, bar.height = "Top 10 content by score", 30, 9
        bar.add_data(Reference(dash, min_col=14, min_row=T + 1, max_row=T + 11), titles_from_data=True)
        bar.set_categories(Reference(dash, min_col=4, min_row=T + 2, max_row=T + 11))
        bar.legend = None
        bar.series[0].graphicalProperties.solidFill = "3B78D8"
        bar.x_axis.scaling.orientation = "maxMin"
        bar.x_axis.delete = bar.y_axis.delete = False
        dash.add_chart(bar, "B52")

    dash.merge_cells(start_row=72, start_column=2, end_row=72, end_column=last_col)
    heading = dash.cell(72, 2, "Key Insights & Strategic Recommendations")
    heading.font = Font(bold=True, size=14, color="FFFFFF", name=F)
    heading.fill = fill(NAVY)
    heading.alignment = Alignment(vertical="center", indent=1)
    dash.row_dimensions[72].height = 30
    dash.merge_cells(start_row=73, start_column=2, end_row=73, end_column=last_col)
    dash.cell(73, 2, "Insights are a snapshot of the exported data at download time.")
    dash.cell(73, 2).font = Font(italic=True, size=9, color="70768D", name=F)
    rows = [(platform, heading, text) for platform, entries in insights.items() for heading, text in entries]
    if not rows:
        rows = [("", "More data needed", "Upload recognized platform exports to unlock insights.")]
    for i, (platform, heading, text) in enumerate(rows, start=74):
        dash.merge_cells(start_row=i, start_column=2, end_row=i, end_column=last_col)
        prefix = f"{platform} - " if platform else ""
        cell = dash.cell(i, 2, f"{prefix}{heading}: {text}")
        cell.fill = fill("FFFFFF" if i % 2 == 0 else "E9EBF6")
        cell.font = Font(name=F, size=11, color=NAVY)
        cell.alignment = Alignment(vertical="center", wrap_text=True, indent=1)
        dash.row_dimensions[i].height = max(45, 16 * (len(cell.value) // 125 + 1))

    if linkedin_posts is not None:
        post_row = max(80, 75 + len(rows))
        dash.merge_cells(start_row=post_row, start_column=2, end_row=post_row, end_column=last_col)
        heading = dash.cell(post_row, 2, "LinkedIn: exported post totals")
        heading.font = Font(bold=True, size=14, color="FFFFFF", name=F)
        heading.fill = fill(NAVY)
        heading.alignment = Alignment(vertical="center", indent=1)
        dash.row_dimensions[post_row].height = 30
        dash.merge_cells(start_row=post_row + 1, start_column=2, end_row=post_row + 1, end_column=last_col)
        note = dash.cell(post_row + 1, 2, f"{linkedin_posts['posts']} exported posts; reporting period not specified. "
                         "Separate from the account-period cards above. Interactions sum available reactions, "
                         "comments, reposts, saves and sends.")
        note.font = Font(italic=True, size=10, color="555C75", name=F)
        note.alignment = Alignment(wrap_text=True, vertical="center")
        dash.row_dimensions[post_row + 1].height = 30
        imp, inter, rate = linkedin_posts["impressions"], linkedin_posts["interactions"], linkedin_posts["rate"]
        for start, label, value, number_format in (
            (2, "Post impressions", imp, "#,##0"),
            (6, "Post interactions", inter, "#,##0"),
            (10, "Post engagement rate", rate, "0.00%"),
        ):
            for rr in (post_row + 2, post_row + 3):
                dash.merge_cells(start_row=rr, start_column=start, end_row=rr, end_column=start + 2)
            label_cell = dash.cell(post_row + 2, start, label)
            label_cell.font = Font(bold=True, color=COL["LinkedIn"], size=10, name=F)
            label_cell.alignment = center
            label_cell.fill = fill("FFFFFF")
            value_cell = dash.cell(post_row + 3, start, value if value is not None else "n/a")
            value_cell.font = Font(bold=True, size=20, color=NAVY, name=F)
            value_cell.number_format = number_format
            value_cell.alignment = center
            value_cell.fill = fill("FFFFFF")
        dash.row_dimensions[post_row + 2].height = 22
        dash.row_dimensions[post_row + 3].height = 32

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
