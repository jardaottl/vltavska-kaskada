#!/usr/bin/env python3
"""Collect weekly snow-water volumes for the Orlík basin and Slapy mezipovodí."""
from __future__ import annotations

import csv
import html
import re
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo


URL = "https://info.chmi.cz/hydroprognoza/zasobyVodyVeSnehu/aktual.htm"
TZ = ZoneInfo("Europe/Prague")
CSV_PATH = Path("docs/snow_data.csv")

HEADER = [
    "datum",
    "vd_orlik_mil_m3",
    "slapy_mezipovodi_mil_m3",
    "součet_mil_m3",
    "čas_stažení",
]


def norm(value: str) -> str:
    value = html.unescape(value).replace("\xa0", " ").strip()
    return " ".join(value.split())


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.page_text: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data: str) -> None:
        self.page_text.append(data)
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(norm(" ".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None
            self.cell = None


def number(value: str) -> float | None:
    value = norm(value).replace(" ", "").replace(",", ".")
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    return None


def read_current_values() -> tuple[str, float, float]:
    request = urllib.request.Request(
        URL,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; VltavaCascadeMonitor/1.0)",
            "Accept-Language": "cs-CZ,cs;q=0.9",
        },
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        page = response.read().decode(
            response.headers.get_content_charset() or "utf-8",
            "replace",
        )

    parser = PageParser()
    parser.feed(page)

    plain_text = norm(" ".join(parser.page_text))
    date_match = re.search(
        r"Zásoby\s+vody\s+ve\s+sněhu\s+k\s+(\d{1,2}\.\d{1,2}\.\d{4})",
        plain_text,
        flags=re.IGNORECASE,
    )
    if not date_match:
        raise RuntimeError("CHMI page did not provide the current report date")

    report_date = datetime.strptime(date_match.group(1), "%d.%m.%Y").date()
    found: dict[str, float] = {}

    for row in parser.rows:
        if len(row) < 3:
            continue

        label = norm(row[0]).casefold()
        values = [value for cell in row[1:] if (value := number(cell)) is not None]

        if len(values) < 2:
            continue

        if re.search(r"\bvd\s+orl[ií]k\b", label):
            found["orlik"] = values[1]  # druhá hodnota je objem v mil. m³
        elif "slapy mezipovodí" in label:
            found["slapy"] = values[1]

    missing = [name for name in ("orlik", "slapy") if name not in found]
    if missing:
        raise RuntimeError(
            "CHMI page did not provide values for: " + ", ".join(missing)
        )

    return report_date.isoformat(), found["orlik"], found["slapy"]


def main() -> None:
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    report_date, orlik, slapy = read_current_values()

    if CSV_PATH.exists() and CSV_PATH.stat().st_size:
        with CSV_PATH.open("r", newline="", encoding="utf-8") as file:
            for row in csv.DictReader(file, delimiter=";"):
                if row.get("datum") == report_date:
                    print(f"CHMI data for {report_date} are already recorded")
                    return

    total = round(orlik + slapy, 3)
    collected_at = datetime.now(TZ).isoformat(timespec="seconds")
    write_header = not CSV_PATH.exists() or CSV_PATH.stat().st_size == 0

    with CSV_PATH.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, delimiter=";")
        if write_header:
            writer.writerow(HEADER)
        writer.writerow([report_date, orlik, slapy, total, collected_at])

    print(
        f"CHMI report {report_date}: "
        f"Orlík {orlik:.3f} + Slapy mezipovodí {slapy:.3f} "
        f"= {total:.3f} million m³"
    )


if __name__ == "__main__":
    main()
