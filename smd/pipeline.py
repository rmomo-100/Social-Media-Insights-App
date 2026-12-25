"""Detect -> parse -> key -> upsert -> report."""
from dataclasses import dataclass, field

import pandas as pd

from .loader import load_uploads
from .parsers import discover
from .parsers.base import Context
from .schema import COLUMNS, add_keys
from .store import upsert

ALL_PLATFORMS = ["Facebook", "Instagram", "LinkedIn", "TikTok", "YouTube"]


@dataclass
class Report:
    detected: list = field(default_factory=list)      # (file, parser name, platform, rows)
    unrecognised: list = field(default_factory=list)  # file names
    platforms_found: list = field(default_factory=list)
    platforms_missing: list = field(default_factory=list)
    added: int = 0
    updated: int = 0
    skipped: int = 0
    warnings: list = field(default_factory=list)
    assumptions: list = field(default_factory=list)

    @property
    def ok(self):
        return bool(self.detected)

    def summary(self) -> str:
        found = ", ".join(self.platforms_found) or "nothing recognised"
        text = f"Found {found}."
        if self.platforms_missing and self.platforms_found:
            text += " No " + ", ".join(self.platforms_missing[:-1]) + (" or " if len(self.platforms_missing) > 1 else "") \
                + self.platforms_missing[-1] + " file."
        return text


def parse_uploads(uploads, ctx):
    parsers = discover()
    frames, report = [], Report()
    for up in uploads:
        matched = False
        for p in parsers:
            try:
                if not p.detect(up):
                    continue
                rows = p.parse(up, ctx)
            except Exception as ex:
                ctx.warn(f"{up.name}: {p.name} failed ({ex})")
                continue
            matched = True
            for r in rows:
                r["platform"], r["source_file"], r["client_id"] = p.platform, up.name, ctx.client_id
            report.detected.append((up.name, p.name, p.platform, len(rows)))
            if rows:
                frames.append(pd.DataFrame(rows))
            else:
                ctx.warn(f"{up.name}: recognised as {p.name} but no usable rows were found")
        if not matched:
            report.unrecognised.append(up.name)
    new = add_keys(pd.concat(frames, ignore_index=True)) if frames else pd.DataFrame(columns=COLUMNS + ["row_key"])
    return new, report


def run(files, client_id, store, end_year=None, today=None, extra_existing=None):
    """files: [(filename, bytes)]. `store` needs load(client_id)/save(client_id, df).

    Returns (master_df, Report). The master is saved only when something was recognised.
    """
    ctx = Context(client_id=client_id, end_year=end_year or None, **({"today": today} if today else {}))
    uploads, errors = load_uploads(files)
    new, report = parse_uploads(uploads, ctx)
    report.warnings = errors + ctx.warnings
    report.assumptions = ctx.assumptions
    existing = store.load(client_id) if extra_existing is None else extra_existing
    if new.empty:
        report.platforms_found = sorted(set(existing["platform"].dropna()), key=ALL_PLATFORMS.index) \
            if not existing.empty else []
        report.platforms_missing = [p for p in ALL_PLATFORMS if p not in report.platforms_found]
        return existing, report
    merged, report.added, report.updated, report.skipped = upsert(existing, new)
    store.save(client_id, merged)
    report.platforms_found = [p for p in ALL_PLATFORMS if p in set(new["platform"])]
    report.platforms_missing = [p for p in ALL_PLATFORMS if p not in report.platforms_found]
    return merged, report
