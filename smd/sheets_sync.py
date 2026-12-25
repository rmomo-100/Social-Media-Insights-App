"""Optional Google Sheets storage. The sheet's `master_data` tab is the source for Looker Studio."""
import pandas as pd
from openpyxl.utils import get_column_letter

from .schema import MASTER_COLUMNS, add_keys

TAB = "master_data"


class SheetsStore:
    """Same interface as LocalStore, backed by one spreadsheet (one per client for white-labelling).

    Needs `gspread` and a service-account dict; share the spreadsheet with the service account's e-mail.
    """

    def __init__(self, spreadsheet_id: str, service_account_info: dict):
        import gspread
        self.sh = gspread.service_account_from_dict(service_account_info).open_by_key(spreadsheet_id)

    def _ws(self):
        import gspread
        try:
            return self.sh.worksheet(TAB)
        except gspread.WorksheetNotFound:
            return self.sh.add_worksheet(TAB, rows=2000, cols=len(MASTER_COLUMNS))

    def load(self, client_id):
        values = self._ws().get_all_values()
        if len(values) < 2:
            return pd.DataFrame(columns=MASTER_COLUMNS)
        df = pd.DataFrame(values[1:], columns=values[0]).replace("", None)
        df = df[df["client_id"] == client_id]
        return add_keys(df) if not df.empty else pd.DataFrame(columns=MASTER_COLUMNS)

    def save(self, client_id, df):
        ws = self._ws()
        others = pd.DataFrame(columns=MASTER_COLUMNS)
        values = ws.get_all_values()
        if len(values) > 1:
            cur = pd.DataFrame(values[1:], columns=values[0]).replace("", None)
            others = cur[cur["client_id"] != client_id]
        out = pd.concat([others, df], ignore_index=True)[MASTER_COLUMNS]
        out = out.astype(object).where(out.notna(), "")
        ws.clear()
        ws.update([MASTER_COLUMNS] + out.values.tolist(), value_input_option="RAW")

    def delete(self, client_id):
        import gspread

        try:
            ws = self.sh.worksheet(TAB)
        except gspread.WorksheetNotFound:
            return False
        values = ws.get_all_values()
        if not values:
            return False
        if values[0].count("client_id") != 1:
            raise ValueError("The master_data sheet must contain exactly one client_id column.")
        client_col = values[0].index("client_id")
        indexes = [i for i, row in enumerate(values[1:], start=2)
                   if len(row) > client_col and row[client_col] == client_id]
        if not indexes:
            return False
        groups = []
        for index in indexes:
            if groups and index == groups[-1][1] + 1:
                groups[-1][1] = index
            else:
                groups.append([index, index])
        last_col = get_column_letter(len(values[0]))
        ws.batch_clear([f"A{start}:{last_col}{end}" for start, end in groups])
        return True
