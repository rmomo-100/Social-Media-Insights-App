"""Master-data storage with idempotent upserts keyed on `row_key`."""
import os
import numpy as np
import pandas as pd

from .schema import MASTER_COLUMNS, add_keys


def upsert(existing: pd.DataFrame, new: pd.DataFrame):
    """Merge `new` into `existing`. Returns (merged, added, updated, skipped).

    A new row whose key already exists is skipped when nothing changed and replaces the old row when
    the value or descriptive fields differ (newer export wins).
    """
    new = new.drop_duplicates("row_key", keep="last")
    if existing is None or existing.empty:
        return new[MASTER_COLUMNS].reset_index(drop=True), len(new), 0, 0
    old = existing.set_index("row_key")
    cur = new.set_index("row_key")
    shared = cur.index.intersection(old.index)
    same = np.isclose(cur.loc[shared, "value"].astype(float), old.loc[shared, "value"].astype(float),
                      equal_nan=True)
    for col in ("content_title", "content_published_at"):
        a = cur.loc[shared, col].fillna("").astype(str).values
        b = old.loc[shared, col].fillna("").astype(str).values
        same &= (a == b) | (a == "")
    changed = shared[~same]
    added = cur.index.difference(old.index)
    merged = old.drop(changed).reset_index()
    merged = pd.concat([merged, cur.loc[changed.union(added)].reset_index()], ignore_index=True)
    return merged[MASTER_COLUMNS], len(added), len(changed), len(shared) - len(changed)


class LocalStore:
    def __init__(self, root=None):
        self.root = root or os.environ.get("SMD_DATA_DIR") or os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "data")

    def _path(self, client_id):
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in client_id) or "default"
        return os.path.join(self.root, safe, "master_data.csv")

    def load(self, client_id):
        p = self._path(client_id)
        if not os.path.exists(p):
            return pd.DataFrame(columns=MASTER_COLUMNS)
        return add_keys(pd.read_csv(p, dtype=str))

    def save(self, client_id, df):
        p = self._path(client_id)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        df.to_csv(p, index=False)

    def delete(self, client_id):
        p = self._path(client_id)
        if not os.path.exists(p):
            return False
        owners = pd.read_csv(p, usecols=["client_id"], dtype=str, keep_default_na=False)["client_id"]
        if not owners.empty and not owners.eq(client_id).all():
            raise ValueError("Saved data belongs to a different client; reset was not performed.")
        os.remove(p)
        return True


class SessionStore:
    """Keeps data in one visitor's session only. Nothing is written to disk or shared between visitors."""
    KEY = "visitor_master_data"

    def __init__(self, session):
        self.session = session

    def load(self, client_id):
        df = self.session.get(self.KEY)
        return pd.DataFrame(columns=MASTER_COLUMNS) if df is None else add_keys(df.copy())

    def save(self, client_id, df):
        self.session[self.KEY] = df.copy()

    def delete(self, client_id):
        return self.session.pop(self.KEY, None) is not None
