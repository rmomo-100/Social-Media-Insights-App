"""Turn uploaded bytes (csv / xlsx / zip) into Upload objects the parsers can inspect."""
import csv
import io
import zipfile
from collections import Counter

import pandas as pd

from .parsers.base import Upload


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("latin-1")


def _csv_upload(name, data):
    text = _decode(data)
    sample = "\n".join(text.splitlines()[:10])
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        delim = ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    multi = [len(r) for r in rows if len(r) >= 2]
    if not multi:
        raise ValueError("no table found")
    width = Counter(multi).most_common(1)[0][0]
    head = next(i for i, r in enumerate(rows) if len(r) == width)
    body = [r for r in rows[head + 1:] if len(r) == width]
    cols = [c.strip() for c in rows[head]]
    return Upload(name=name, df=pd.DataFrame(body, columns=cols),
                  preamble=[r[0] for r in rows[:head] if r])


def load_uploads(files):
    """files: iterable of (filename, bytes). Returns (uploads, errors)."""
    uploads, errors = [], []
    for name, data in files:
        low = name.lower()
        try:
            if low.endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    inner = [(f"{name}/{n}", z.read(n)) for n in z.namelist()
                             if not n.endswith("/") and not n.startswith("__MACOSX")]
                u, e = load_uploads(inner)
                uploads += u
                errors += e
            elif low.endswith((".xlsx", ".xlsm", ".xls")):
                sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=object)
                uploads.append(Upload(name=name, sheets=sheets))
            elif low.endswith((".csv", ".tsv", ".txt")):
                uploads.append(_csv_upload(name, data))
            else:
                errors.append(f"{name}: unsupported file type")
        except Exception as ex:
            errors.append(f"{name}: could not be read ({ex})")
    return uploads, errors
