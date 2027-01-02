#!/usr/bin/env python3
"""Sprawdza kompletność wpisów w rejestrach WDROŻENIA.md i REJESTR-NARUSZEN.md."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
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
    title: str = ""


@dataclass
class Overdue:
    source: Path
    line: int
    identifier: str
    owner: str
    deadline: str
    days_overdue: int


def registry_report(entries: list[Entry], today: date, *, limit: int = 10) -> dict:
    """Build a stable operational summary of registry entries."""
    closed = [entry for entry in entries if closed_entry(entry.status)]
    open_entries = [entry for entry in entries if not closed_entry(entry.status)]
    upcoming = []
    without_iso_deadline = 0
    for entry in open_entries:
        match = DATE_RE.search(entry.deadline)
        if not match:
            without_iso_deadline += 1
            continue
        try:
            due = date.fromisoformat(match.group(1))
        except ValueError:
            without_iso_deadline += 1
            continue
        if due >= today:
            upcoming.append({
                "source": str(entry.source), "line": entry.line,
                "id": entry.identifier, "owner": entry.owner,
                "deadline": due.isoformat(), "days_until": (due - today).days,
            })
    upcoming.sort(key=lambda item: (item["deadline"], item["id"], item["line"]))
    by_status = Counter(entry.status.strip() for entry in entries)
    by_owner = Counter(entry.owner.strip() for entry in entries if not cell_empty(entry.owner))
    return {
        "summary": {
            "entry_count": len(entries), "closed_count": len(closed),
            "open_count": len(open_entries), "overdue_count": len(overdue_entries(entries, today)),
            "open_without_iso_deadline_count": without_iso_deadline,
        },
        "by_status": dict(sorted(by_status.items(), key=lambda item: item[0].casefold())),
        "by_owner": dict(sorted(by_owner.items(), key=lambda item: item[0].casefold())),
        "upcoming": upcoming[:limit],
    }


def format_registry_report(report: dict) -> str:
    summary = report["summary"]
    lines = [
        f"Rejestr: {summary['entry_count']} wpisów; zamknięte {summary['closed_count']}; "
        f"otwarte {summary['open_count']}; zaległe {summary['overdue_count']}; "
        f"otwarte bez daty ISO {summary['open_without_iso_deadline_count']}.",
        "Statusy:",
    ]
    lines.extend(f"- {status or '(pusty)'}: {count}" for status, count in report["by_status"].items())
    lines.append("Właściciele:")
    lines.extend(f"- {owner}: {count}" for owner, count in report["by_owner"].items())
    lines.append("Najbliższe terminy:")
    if report["upcoming"]:
        lines.extend(
            f"- {row['deadline']} ({row['days_until']} dni): {row['id']} — {row['owner']} "
            f"({row['source']}:{row['line']})"
            for row in report["upcoming"]
        )
    else:
        lines.append("- brak")
    return "\n".join(lines)


def cell_empty(value: str) -> bool:
    cleaned = re.sub(r"[*`_]", "", value).strip().lower()
    return not cleaned or cleaned in EMPTY


def split_row(line: str) -> list[str]:
    """Split a Markdown table row, preserving escaped pipes inside cells."""
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    cells: list[str] = []
    cell: list[str] = []
    backslashes = 0
    for char in row:
        if char == "|" and backslashes % 2 == 0:
            cells.append("".join(cell).strip())
            cell = []
        else:
            if char == "|":
                cell.pop()  # The last backslash escapes this pipe.
            cell.append(char)
        backslashes = backslashes + 1 if char == "\\" else 0
    if cell or not row.endswith("|") or backslashes % 2:
        cells.append("".join(cell).strip())
    return cells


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
        cells = split_row(line)
        normalized = [re.sub(r"[*`_]", "", value).strip().lower() for value in cells]
        if {"wdrożenie", "właściciel", "termin", "kryterium done", "status"}.issubset(normalized):
            header = normalized
            indexes = {name: normalized.index(name) for name in ("#", "wdrożenie", "właściciel", "termin", "kryterium done", "status") if name in normalized}
            continue
        if header is None or all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            continue
        # Markdown permits omitted trailing cells; treat them as empty fields.
        cells.extend([""] * max(0, len(header) - len(cells)))
        ident = cells[indexes.get("#", 0)]
        if cell_empty(ident):
            continue
        ident = re.sub(r"[*`#]", "", ident).strip()
        owner, deadline = cells[indexes["właściciel"]], cells[indexes["termin"]]
        done, status = cells[indexes["kryterium done"]], cells[indexes["status"]]
        entry = Entry(path, number, ident, owner, deadline, done, status, cells[indexes["wdrożenie"]])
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


def work_plan(entries: list[Entry], today: date, days: int) -> dict:
    """Group open work by deadline, including entries without a usable date."""
    groups = {key: [] for key in ("overdue", "today", "upcoming", "without_date")}
    for entry in entries:
        if closed_entry(entry.status):
            continue
        match = DATE_RE.search(entry.deadline)
        try:
            due = date.fromisoformat(match.group(1)) if match else None
        except ValueError:
            due = None
        row = {"source": str(entry.source), "line": entry.line, "id": entry.identifier,
               "title": entry.title, "owner": entry.owner, "deadline": entry.deadline}
        if due is None:
            groups["without_date"].append(row)
        elif due < today:
            row.update(date=due.isoformat(), days_until=(due - today).days)
            groups["overdue"].append(row)
        elif due == today:
            row.update(date=due.isoformat(), days_until=0)
            groups["today"].append(row)
        elif (due - today).days <= days:
            row.update(date=due.isoformat(), days_until=(due - today).days)
            groups["upcoming"].append(row)
    for rows in groups.values():
        rows.sort(key=lambda row: (row.get("date", ""), row["source"], row["line"], row["id"]))
    return groups


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Waliduje wymagane pola tabeli wdrożeń Markdown.")
    parser.add_argument("pliki", nargs="*", type=Path, default=[Path("WDROZENIA.md")], help="pliki Markdown z tabelą wdrożeń")
    parser.add_argument("--dzis", type=date.fromisoformat, default=date.today(), help="data odniesienia YYYY-MM-DD (domyślnie dziś)")
    parser.add_argument("--json", action="store_true", help="wypisz raport JSON dla narzędzi")
    parser.add_argument("--zaleglosci", action="store_true", help="pokaż otwarte wdrożenia po terminie; kod 1, gdy są zaległości")
    parser.add_argument("--raport", action="store_true", help="pokaż podsumowanie statusów, właścicieli i najbliższych terminów")
    parser.add_argument("--wlasciciele", action="store_true", help="pokaż zaległości według właściciela; kod 1, gdy są zaległości")
    parser.add_argument("--plan", action="store_true", help="pokaż plan otwartych wdrożeń według terminów")
    parser.add_argument("--wlasciciel", help="pokaż w planie wpisy o dokładnie takim właścicielu (bez rozróżniania wielkości liter)")
    parser.add_argument("--dni", type=int, default=7, help="liczba nadchodzących dni w planie (domyślnie 7)")
    parser.add_argument("--limit", type=int, default=10, help="maksymalna liczba terminów w raporcie (domyślnie 10)")
    args = parser.parse_args(argv)
    if args.wlasciciel is not None and (not args.plan or not args.wlasciciel.strip()):
        parser.error("--wlasciciel wymaga --plan i niepustej wartości")
    if args.plan and (args.raport or args.zaleglosci or args.wlasciciele):
        parser.error("--plan nie można łączyć z innymi trybami raportu")
    if args.dni < 0:
        parser.error("--dni musi być nieujemne")
    if args.wlasciciele and (args.raport or args.zaleglosci):
        parser.error("--wlasciciele nie można łączyć z --raport ani --zaleglosci")
    if args.limit < 0:
        parser.error("--limit musi być nieujemny")
    problems: list[str] = []
    found = 0
    all_entries: list[Entry] = []
    for path in args.pliki:
        if not path.is_file():
            problems.append(f"{path}: nie znaleziono pliku")
            continue
        entries, errors = parse_table(path, args.dzis, check_deadlines=not (args.zaleglosci or args.raport or args.wlasciciele or args.plan))
        if not entries and not errors:
            problems.append(f"{path}: nie znaleziono wpisów w tabeli wdrożeń z wymaganymi kolumnami")
        found += len(entries)
        all_entries.extend(entries)
        problems.extend(errors)
    if args.plan:
        if not found and not problems:
            problems.append("Nie znaleziono tabeli wdrożeń z wymaganymi kolumnami.")
        selected_entries = all_entries
        if args.wlasciciel is not None:
            owner = args.wlasciciel.strip().casefold()
            selected_entries = [entry for entry in all_entries if entry.owner.strip().casefold() == owner]
        groups = work_plan(selected_entries, args.dzis, args.dni)
        report = {"date": args.dzis.isoformat(), "days": args.dni, "groups": groups, "errors": problems}
        if args.json:
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        else:
            print(f"Plan na {args.dzis.isoformat()}; nadchodzące dni: {args.dni}.")
            for key, label in (("overdue", "Po terminie"), ("today", "Dzisiaj"),
                               ("upcoming", "Nadchodzące"), ("without_date", "Bez daty ISO")):
                print(f"{label} ({len(groups[key])}):")
                for row in groups[key]:
                    print(f"- {row['id']}: {row['title']} — {row['owner']}; {row['deadline']} "
                          f"({row['source']}:{row['line']})")
            for problem in problems:
                print(f"Błąd: {problem}")
        return 1 if problems else 0
    if args.wlasciciele:
        if not found and not problems:
            problems.append("Nie znaleziono tabeli wdrożeń z wymaganymi kolumnami.")
        overdue = overdue_entries(all_entries, args.dzis)
        grouped: dict[str, list[Overdue]] = {}
        for item in overdue:
            owner = item.owner.strip() if not cell_empty(item.owner) else ""
            grouped.setdefault(owner, []).append(item)
        owners = [
            {"owner": owner, "overdue_count": len(items),
             "max_days_overdue": max(item.days_overdue for item in items),
             "entries": [
                 {"source": str(item.source), "line": item.line, "id": item.identifier,
                  "deadline": item.deadline, "days_overdue": item.days_overdue}
                 for item in items
             ]}
            for owner, items in sorted(grouped.items(), key=lambda pair: (pair[0].casefold(), pair[0]))
        ]
        if args.json:
            print(json.dumps({"owners": owners, "errors": problems,
                              "summary": {"overdue_count": len(overdue), "owner_count": len(owners),
                                          "entry_count": found, "error_count": len(problems)}},
                             ensure_ascii=False, sort_keys=True))
        else:
            if not owners:
                print("Brak zaległości według właścicieli.")
            for owner in owners:
                print(f"{owner['owner'] or '(brak właściciela)'}: {owner['overdue_count']} zaległości; "
                      f"najstarsza {owner['max_days_overdue']} dni po terminie")
                for item in owner["entries"]:
                    print(f"- {item['id']}: {item['deadline']}, {item['days_overdue']} dni po terminie "
                          f"({item['source']}:{item['line']})")
            for problem in problems:
                print(f"Błąd: {problem}")
        return 1 if overdue or problems else 0
    if args.raport:
        if not found and not problems:
            problems.append("Nie znaleziono tabeli wdrożeń z wymaganymi kolumnami.")
        report = registry_report(all_entries, args.dzis, limit=args.limit)
        report["errors"] = problems
        if args.json:
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
        else:
            print(format_registry_report(report))
            for problem in problems:
                print(f"Błąd: {problem}")
        return 1 if problems else 0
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
