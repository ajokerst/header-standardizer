"""Reading headers and writing results."""

from __future__ import annotations

import codecs
import csv
import io
import json
import os
import re
from pathlib import Path

TEXT_TYPES = {".csv", ".txt", ".tsv"}
EXCEL_TYPES = {".xlsx", ".xlsm"}
SUPPORTED = TEXT_TYPES | EXCEL_TYPES


class FileProblem(Exception):
    """A problem worth showing to the person using the tool, in plain words."""


def detect_encoding(path: Path) -> str:
    """UTF-8 (with or without a byte order mark), UTF-16, or the older Windows code page."""
    with open(path, "rb") as f:
        start = f.read(4)
        if start.startswith((b"\xff\xfe", b"\xfe\xff")):
            return "utf-16"
        f.seek(0)
        decoder = codecs.getincrementaldecoder("utf-8")()
        try:
            while chunk := f.read(1 << 20):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            return "cp1252"
    # Keep the byte order mark only if the file has one, so copies match the original.
    return "utf-8-sig" if start.startswith(b"\xef\xbb\xbf") else "utf-8"


def detect_delimiter(path: Path, encoding: str) -> str:
    if path.suffix.lower() == ".tsv":
        return "\t"
    with open(path, encoding=encoding, errors="replace", newline="") as f:
        first = record = f.readline()
        # A quoted header can contain a line break. Give up after a while: it may be a stray quote.
        for _ in range(50):
            if record.count('"') % 2 == 0:
                first = record
                break
            record += f.readline()
    line = re.sub(r'"[^"]*"', "", first)  # ignore delimiters inside quotes
    best = max(",;\t|", key=line.count)
    return best if line.count(best) else ","


def list_sheets(path: Path) -> list[str]:
    if path.suffix.lower() not in EXCEL_TYPES:
        return []
    book = _open_workbook(path, read_only=True)
    try:
        return [s.title for s in book.worksheets]
    finally:
        book.close()


def _open_workbook(path: Path, **kwargs):
    try:
        import openpyxl
    except ImportError:
        raise FileProblem("Excel files need the openpyxl package. Run: pip install openpyxl") from None
    try:
        return openpyxl.load_workbook(path, **kwargs)
    except Exception as exc:
        raise FileProblem(f"{path.name} could not be opened as an Excel file: {exc}") from exc


def read_headers(path: Path, delimiter: str | None = None, sheet: str | None = None) -> list[str]:
    """The first row, exactly as written in the file."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind == ".xls":
        raise FileProblem(f"{path.name} is in the old .xls format. Open it in Excel, save it as .xlsx, and try again.")
    if kind not in SUPPORTED:
        raise FileProblem(f"{path.name} is not a supported file type. Use {', '.join(sorted(SUPPORTED))}.")
    if kind in TEXT_TYPES:
        encoding = detect_encoding(path)
        with open(path, encoding=encoding, newline="") as f:
            row = next(csv.reader(f, delimiter=delimiter or detect_delimiter(path, encoding)), [])
    else:
        book = _open_workbook(path, read_only=True, data_only=True)
        try:
            ws = _pick_sheet(book, sheet, path)
            row = list(next(ws.iter_rows(min_row=1, max_row=1, values_only=True), []))
        finally:
            book.close()
        while row and row[-1] is None:
            row.pop()
    headers = ["" if v is None else str(v) for v in row]
    if not any(h.strip() for h in headers):
        raise FileProblem(f"{path.name} has nothing in its first row, so there are no headers to clean.")
    return headers


def _pick_sheet(book, sheet, path):
    if sheet is None:
        return book.worksheets[0]
    if sheet not in book.sheetnames:
        raise FileProblem(f"{path.name} has no sheet named '{sheet}'. Its sheets are: {', '.join(book.sheetnames)}.")
    return book[sheet]


def _read_pairs(path: Path, first: str, second: str) -> list[tuple[str, str]]:
    path = Path(path)
    encoding = detect_encoding(path)
    with open(path, encoding=encoding, newline="") as f:
        rows = csv.DictReader(f, delimiter=detect_delimiter(path, encoding))
        names = {(n or "").strip().lower(): n for n in rows.fieldnames or []}
        if first.lower() not in names or second.lower() not in names:
            raise FileProblem(f"{path.name} must have a first row with the columns {first} and {second}.")
        a, b = names[first.lower()], names[second.lower()]
        return [((r[a] or "").strip() if first == "Word" else (r[a] or ""), (r[b] or "").strip()) for r in rows]


def load_abbreviations(path: Path) -> dict[str, str]:
    """A blank abbreviation is kept: it switches off a word from the built-in list."""
    return {w: s for w, s in _read_pairs(path, "Word", "Abbreviation") if w}


def save_abbreviations(path: Path, pairs: dict[str, str]) -> None:
    """Add words to an abbreviations file, or create it. Everything already in the file stays as it is."""
    path = Path(path)
    out = io.StringIO()
    if path.exists():
        load_abbreviations(path)  # refuses a file that is not an abbreviations file
        encoding = detect_encoding(path)
        delimiter = detect_delimiter(path, encoding)
        text = path.read_bytes().decode(encoding)
        columns = [(c or "").strip().lower() for c in next(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))]
        ending = "\r\n" if "\r\n" in text else "\n"
        if not text.endswith("\n"):
            text += ending
    else:
        encoding, delimiter, columns, ending, text = "utf-8-sig", ",", ["word", "abbreviation"], "\r\n", "Word,Abbreviation\r\n"
    writer = csv.writer(out, delimiter=delimiter, lineterminator=ending)
    for word, short in pairs.items():
        writer.writerow([{"word": word, "abbreviation": short}.get(c, "") for c in columns])
    try:
        data = (text + out.getvalue()).encode(encoding)
    except UnicodeEncodeError:
        raise FileProblem(f"{path.name} can't hold these letters. Save it as UTF-8 in your editor first.") from None
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


BUILT_IN = Path(__file__).resolve().parent / "data" / "abbreviations.csv"


def choose_abbreviations(built_in: bool = False, own: dict[str, str] | None = None) -> dict[str, str]:
    """The built-in list, your own list, or both. Your own entries come last, so they win."""
    pairs = load_abbreviations(BUILT_IN) if built_in else {}
    for word, short in (own or {}).items():
        pairs.pop(word, None)
        pairs[word] = short
    return pairs


# A type such as nvarchar(50), decimal(18, 2), datetime2(3) or varbinary(max). Anything else is refused,
# because it is written into a SQL script as is.
_TYPE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\s*\(\s*(?:max|\d+)(?:\s*,\s*\d+)?\s*\))?", re.IGNORECASE)


def load_types(path: Path) -> dict[str, str]:
    result = {}
    for column, sql_type in _read_pairs(path, "Column", "Type"):
        if not column.strip() or not sql_type:
            continue
        if not _TYPE.fullmatch(sql_type):
            raise FileProblem(f"'{sql_type}' (for column '{column}') is not a data type this tool recognizes.")
        result[column] = sql_type
    return result


def quote_name(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def _sql_text(value: str) -> str:
    return "N'" + value.replace("'", "''") + "'"


def rename_sql(headers, names, schema: str, table: str) -> str:
    """sp_rename for each changed column."""
    target = f"{quote_name(schema)}.{quote_name(table)}"
    lines = [f"-- Renames columns in {_comment(target)} to their standardized names.",
             "-- Views, procedures and reports that use the old names need updating separately."]
    changed = [(o, n) for o, n in zip(headers, names) if o != n and o]
    # Go through temporary names when an old name is also someone else's new name (A -> B while B -> C).
    old_names = {o.upper() for o, _ in changed}
    clash = any(n.upper() in old_names and n.upper() != o.upper() for o, n in changed)
    if clash:
        steps = [(o, f"__rename_{i}") for i, (o, _) in enumerate(changed, 1)]
        steps += [(f"__rename_{i}", n) for i, (_, n) in enumerate(changed, 1)]
    else:
        steps = changed
    for old, new in steps:
        lines.append(f"EXEC sp_rename {_sql_text(target + '.' + quote_name(old))}, {_sql_text(new)}, 'COLUMN';")
    return "\n".join(lines) + "\n"


def types_sql(headers, names, types: dict[str, str], schema: str, table: str) -> str:
    """ALTER COLUMN for each column that has a type listed."""
    target = f"{quote_name(schema)}.{quote_name(table)}"
    lines = [f"-- Sets data types in {_comment(target)}. Every column listed here will allow NULL.",
             "-- Changing a type can fail, or change stored values. Try it on a copy first."]
    lookup = {k.upper(): v for k, v in types.items()}
    for old, new in zip(headers, names):
        if sql_type := lookup.get(old.upper()):
            lines.append(f"ALTER TABLE {target} ALTER COLUMN {quote_name(new)} {sql_type} NULL;")
    return "\n".join(lines) + "\n"


def _comment(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text)


def adf_mapping(headers, names) -> dict:
    """The "translator" section of an Azure Data Factory or Fabric Copy activity."""
    return {
        "type": "TabularTranslator",
        "mappings": [{"source": {"name": o, "type": "String", "physicalType": "String"},
                      "sink": {"name": n, "type": "String", "physicalType": "String"}}
                     for o, n in zip(headers, names)],
    }


def write_outputs(source: Path, headers, names, out_dir: Path, *, delimiter=None, sheet=None,
                  copy_data=True, adf=False, schema="dbo", table=None, types=None, overwrite=False) -> list[Path]:
    """Write the chosen results to <out_dir>/<file name>/ and return their paths. The source is never changed."""
    source = Path(source)
    folder = Path(out_dir) / source.stem
    kind = source.suffix.lower()
    plan = {"mapping": folder / f"{source.stem}_mapping.csv"}
    if copy_data:
        plan["data"] = folder / f"{source.stem}_clean{'.xlsx' if kind == '.xlsm' else kind}"
    if adf:
        plan["adf"] = folder / f"{source.stem}_adf_mapping.json"
    if table:
        plan["rename"] = folder / f"{source.stem}_rename.sql"
        if types:
            plan["types"] = folder / f"{source.stem}_types.sql"
    existing = [p.name for p in plan.values() if p.exists()]
    if existing and not overwrite:
        raise FileProblem(f"These files already exist in {folder}: {', '.join(existing)}. "
                          "Choose another folder, or allow overwriting.")
    folder.mkdir(parents=True, exist_ok=True)

    def save(key, writer):
        final = plan[key]
        temp = final.with_name(final.name + ".tmp")
        try:
            writer(temp)
            os.replace(temp, final)
        finally:
            temp.unlink(missing_ok=True)

    def mapping(p):
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Original", "Standardized"])
            w.writerows(zip(headers, names))

    save("mapping", mapping)
    if copy_data:
        if kind in TEXT_TYPES:
            save("data", lambda p: _copy_text(source, p, names, delimiter))
        else:
            save("data", lambda p: _copy_excel(source, p, names, sheet))
    if adf:
        save("adf", lambda p: p.write_text(json.dumps(adf_mapping(headers, names), indent=2, ensure_ascii=False),
                                           encoding="utf-8"))
    if table:
        save("rename", lambda p: p.write_text(rename_sql(headers, names, schema, table), encoding="utf-8-sig"))
        if types:
            save("types", lambda p: p.write_text(types_sql(headers, names, types, schema, table), encoding="utf-8-sig"))
    return list(plan.values())


def _copy_text(source: Path, target: Path, names, delimiter):
    """Replace the header row and copy everything after it unchanged."""
    encoding = detect_encoding(source)
    delimiter = delimiter or detect_delimiter(source, encoding)
    with open(source, encoding=encoding, newline="") as src, open(target, "w", encoding=encoding, newline="") as dst:
        # Read whole lines until the header row is complete: a quoted header can contain a line break.
        used = []

        def lines():
            for line in src:
                used.append(line)
                yield line

        next(csv.reader(lines(), delimiter=delimiter))
        ending = "\r\n" if used[-1].endswith("\r\n") else "\n"
        csv.writer(dst, delimiter=delimiter, lineterminator=ending).writerow(names)
        while chunk := src.read(1 << 20):
            dst.write(chunk)


def _copy_excel(source: Path, target: Path, names, sheet):
    book = _open_workbook(source)
    try:
        ws = _pick_sheet(book, sheet, source)
        for merged in list(ws.merged_cells.ranges):
            if merged.min_row == 1:  # only the first cell of a merged range can hold a name
                ws.unmerge_cells(str(merged))
        for i, name in enumerate(names, 1):
            ws.cell(row=1, column=i).value = name
        for tbl in ws.tables.values():
            # An Excel table keeps its own copy of the headers. If they disagree, Excel reports a damaged file.
            first_col, first_row, last_col, _ = _bounds(tbl.ref)
            if first_row == 1 and tbl.headerRowCount != 0:
                for column, i in zip(tbl.tableColumns, range(first_col, last_col + 1)):
                    if i <= len(names):
                        column.name = names[i - 1]
        with open(target, "wb") as f:
            book.save(f)
    finally:
        book.close()


def _bounds(ref):
    from openpyxl.utils import range_boundaries
    return range_boundaries(ref)
