#!/usr/bin/env python3
"""Sprawdza kompletność wpisów w rejestrach WDROŻENIA.md i REJESTR-NARUSZEN.md."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path


EMPTY = {"", "-", "—", "n/a", "brak", "todo", "tbd"}
DATE_RE = re.compile(r"(?<!\d)(20\d{2}-\d{2}-\d{2})(?!\d)")


@dataclass
class Entry:
    source: Path
    line: int
    identifier: str
    owner: str
    deadline: str
    done: str
    status: str


@dataclass
class Overdue:
    source: Path
    line: int
    identifier: str
    owner: str
    deadline: str
    days_overdue: int


def cell_empty(value: str) -> bool:
    cleaned = re.sub(r"[*`_]", "", value).strip().lower()
    return not cleaned or cleaned in EMPTY


def parse_table(path: Path, today: date, *, check_deadlines: bool = True) -> tuple[list[Entry], list[str]]:
    entries: list[Entry] = []
    errors: list[str] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    header: list[str] | None = None
    indexes: dict[str, int] = {}
    seen: dict[str, int] = {}

    for number, line in enumerate(lines, 1):
        if not line.strip().startswith("|"):
            continue
        cells = [part.strip() for part in line.strip().strip("|").split("|")]
        normalized = [re.sub(r"[*`_]", "", value).strip().lower() for value in cells]
        if {"wdrożenie", "właściciel", "termin", "kryterium done", "status"}.issubset(normalized):
            header = normalized
            indexes = {name: normalized.index(name) for name in ("#", "wdrożenie", "właściciel", "termin", "kryterium done", "status") if name in normalized}
            continue
        if header is None or all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        if len(cells) < max(indexes.values(), default=0) + 1:
            continue
        ident = cells[indexes.get("#", 0)]
        if cell_empty(ident):
            continue
        ident = re.sub(r"[*`#]", "", ident).strip()
        owner, deadline = cells[indexes["właściciel"]], cells[indexes["termin"]]
        done, status = cells[indexes["kryterium done"]], cells[indexes["status"]]
        entry = Entry(path, number, ident, owner, deadline, done, status)
        entries.append(entry)
        if ident in seen:
            errors.append(f"{path}:{number}: zduplikowane ID {ident} (pierwszy wpis: linia {seen[ident]})")
        else:
            seen[ident] = number
        closed = "✅" in status or bool(re.search(r"\b(zamknięte|zamkniete|ukończone|ukonczone)\b", status, re.I))
        prefix = f"{path}:{number}: wpis {ident}"
        if cell_empty(owner):
            errors.append(f"{prefix}: brak właściciela")
        if cell_empty(deadline):
            errors.append(f"{prefix}: brak terminu")
        if cell_empty(done):
            errors.append(f"{prefix}: brak kryterium done")
        if not closed:
            match = DATE_RE.search(deadline)
            if match:
                try:
                    due = date.fromisoformat(match.group(1))
                except ValueError:
                    errors.append(f"{prefix}: nieprawidłowa data terminu {match.group(1)}")
                else:
                    if check_deadlines and due < today:
                        errors.append(f"{prefix}: termin {due.isoformat()} minął, a wpis jest otwarty")
    return entries, errors


def closed_entry(status: str) -> bool:
    return "✅" in status or bool(re.search(r"\b(zamknięte|zamkniete|ukończone|ukonczone)\b", status, re.I))


def overdue_entries(entries: list[Entry], today: date) -> list[Overdue]:
    """Return open entries with an explicit ISO date before the reference day."""
    overdue: list[Overdue] = []
    for entry in entries:
        if closed_entry(entry.status):
            continue
        match = DATE_RE.search(entry.deadline)
        if not match:
            continue
        try:
            due = date.fromisoformat(match.group(1))
        except ValueError:
            continue
        days = (today - due).days
        if days > 0:
            overdue.append(Overdue(entry.source, entry.line, entry.identifier, entry.owner, due.isoformat(), days))
    return sorted(overdue, key=lambda item: (-item.days_overdue, item.deadline, item.identifier, item.line))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Waliduje wymagane pola tabeli wdrożeń Markdown.")
    parser.add_argument("pliki", nargs="*", type=Path, default=[Path("WDROZENIA.md")], help="pliki Markdown z tabelą wdrożeń")
    parser.add_argument("--dzis", type=date.fromisoformat, default=date.today(), help="data odniesienia YYYY-MM-DD (domyślnie dziś)")
    parser.add_argument("--json", action="store_true", help="wypisz raport JSON dla narzędzi")
    parser.add_argument("--zaleglosci", action="store_true", help="pokaż otwarte wdrożenia po terminie; kod 1, gdy są zaległości")
    args = parser.parse_args(argv)
    problems: list[str] = []
    found = 0
    all_entries: list[Entry] = []
    for path in args.pliki:
        if not path.is_file():
            problems.append(f"{path}: nie znaleziono pliku")
            continue
        entries, errors = parse_table(path, args.dzis, check_deadlines=not args.zaleglosci)
        found += len(entries)
        all_entries.extend(entries)
        problems.extend(errors)
    if args.zaleglosci:
        overdue = overdue_entries(all_entries, args.dzis)
        if args.json:
            report = {
                "overdue": [
                    {"source": str(item.source), "line": item.line, "id": item.identifier,
                     "owner": item.owner, "deadline": item.deadline, "days_overdue": item.days_overdue}
                    for item in overdue
                ],
                "errors": problems,
                "summary": {"overdue_count": len(overdue), "error_count": len(problems), "entry_count": found},
            }
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        elif overdue or problems:
            for item in overdue:
                print(f"{item.identifier}: {item.owner} — termin {item.deadline}, {item.days_overdue} dni po terminie ({item.source}:{item.line})")
            for problem in problems:
                print(f"Błąd: {problem}")
            print(f"Zaległości: {len(overdue)}; wpisów: {found}.")
        else:
            print(f"Brak zaległości; sprawdzono {found} wpisów.")
        return 1 if overdue or problems else 0
    if not found and not problems:
        problems.append("Nie znaleziono tabeli wdrożeń z wymaganymi kolumnami.")
    if args.json:
        report = {
            "errors": problems,
            "warnings": [],
            "summary": {
                "error_count": len(problems),
                "warning_count": 0,
                "entry_count": found,
            },
        }
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        return 1 if problems else 0
    if problems:
        print("Błędy walidacji rejestru:")
        for problem in problems:
            print(f"- {problem}")
        print(f"Łącznie błędów: {len(problems)}; wpisów: {found}.")
        return 1
    print(f"OK: sprawdzono {found} wpisów; nie znaleziono błędów.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
