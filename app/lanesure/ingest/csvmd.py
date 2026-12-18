"""CSV and Markdown reading (T032): the IT export is semicolon-delimited and cp1252; approval emails are one row
per message; Markdown is split by heading, bullet or paragraph by the chunker."""
from __future__ import annotations

import csv
import io


def read_text_file(path: str) -> str:
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def read_csv_rows(path: str) -> list[dict]:
    text = read_text_file(path)
    sample = text[:2048]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    return [dict(r) for r in csv.DictReader(io.StringIO(text), delimiter=delimiter)]
