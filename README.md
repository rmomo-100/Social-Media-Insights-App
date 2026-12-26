# Social Media Dashboard Builder

Drop social media exports (CSV / XLSX / ZIP) and get the standardised master data plus the dashboard workbook.
Use **Reset dashboard** to clear the current uploads and dashboard and permanently delete saved data for the
selected client and storage destination. A confirmation is required; other clients are not deleted.

```
pip install -r requirements.txt
streamlit run app.py
```

- **Detection** is by column headers/sheet names (`smd/parsers/*`), never file names. The report lists what was found and what is missing.
- Instagram supports the combined analytics CSV (`section`, `record_id`, `metric`, `value` and period columns), as well as the content export. LinkedIn supports analytics workbooks with discovery, engagement, follower, post and demographic sheets.
- LinkedIn account-period cards remain separate from exported post totals, whose reporting period may be unspecified. Post interactions sum the available reactions, comments, reposts, saves and sends; the post engagement rate divides this sum by post impressions when both totals cover the same posts.
- **Add a platform**: add a module in `smd/parsers/` exposing `PARSERS = [Parser(name, platform, detect, parse)]`; nothing else changes.
- **Safe re-uploads**: every row has a `row_key` (client, platform, record type, date, hour, period, content id, metric, dimension). Existing keys are skipped if unchanged or updated if the value changed.
- **TikTok dates have no year**: inferred from today's date and the sequence of dates; override in the sidebar.
- **Privacy**: by default each visitor's data stays in their own session and is not saved by the app. Set `SMD_OWNER_MODE=1` on a private copy only to turn on saved data, Client IDs and Google Sheets.
- **client_id** is on every row; in owner mode data is stored per client in `data/<client_id>/master_data.csv` (override with `SMD_DATA_DIR`).
- The app and downloaded workbook provide insights for each uploaded platform when supporting metrics are available. They distinguish daily account data, period summaries, and post-level metrics, whose coverage can differ. YouTube insights can include peak year in the period data, watch-time leader, thumbnail opportunity, and subscriber gains. Period totals cover only included videos and dates; they are not necessarily channel-wide or all-time totals. Workbook insights are a snapshot taken at download time.
- **Google Sheets (optional)**: add a service account to `.streamlit/secrets.toml` as `[gcp_service_account]`, share the sheet with it, tick the sidebar option and enter the Sheet ID. The `master_data` tab can be used as a Looker Studio source.
- Tests: `python -m pytest`.
