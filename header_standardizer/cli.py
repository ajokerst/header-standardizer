"""Command line entry point. With no arguments, the window opens instead."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .core import Options, clean, standardize
from .files import FileProblem, choose_abbreviations, list_sheets, load_abbreviations, load_types, read_headers, \
    save_abbreviations, write_outputs


def build_parser():
    p = argparse.ArgumentParser(prog="header-standardizer",
                                description="Turn messy column headers into clean, consistent column names.")
    p.add_argument("files", nargs="*", type=Path, help="CSV, TSV, TXT or Excel (.xlsx, .xlsm) files")
    p.add_argument("--name", action="append", metavar="TEXT", help="clean one name and print it; can be repeated")
    p.add_argument("-o", "--out", type=Path, help="folder for the results; without it, names are only shown")
    p.add_argument("-a", "--abbreviations", type=Path, help="CSV file with the columns Word and Abbreviation")
    p.add_argument("-b", "--built-in", action="store_true",
                   help="use the built-in abbreviations; entries in your own file win")
    p.add_argument("--suggest", action="store_true",
                   help="look up abbreviations online for words that have none; asks first, and saves your picks "
                        "in the --abbreviations file")
    p.add_argument("--lower", action="store_true", help="lower case names instead of upper case")
    p.add_argument("--split-camel", action="store_true", help="split customerName into CUSTOMER_NAME")
    p.add_argument("--max-length", type=int, default=128, help="longest name allowed (8 to 128, default 128)")
    p.add_argument("--delimiter", help="separator for text files, such as ; or | (type tab for a tab); default: detect")
    p.add_argument("--sheet", help="Excel sheet to use; default: the first")
    p.add_argument("--no-data", action="store_true", help="don't write a copy of the data with the new headers")
    p.add_argument("--adf", action="store_true", help="also write a column mapping for Azure Data Factory or Fabric")
    p.add_argument("--table", help="also write a SQL script that renames the columns of this table (one file at a time)")
    p.add_argument("--schema", default="dbo", help="schema of --table (default dbo)")
    p.add_argument("--types", type=Path, help="CSV with the columns Column and Type; adds a script that sets data types")
    p.add_argument("--overwrite", action="store_true", help="replace results that already exist")
    p.add_argument("--version", action="version", version=__version__)
    return p


def _answer(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:  # nobody is there to answer
        print()
        return ""


def _suggest(args, options) -> None:
    """Ask, look up, let the person pick, and save the picks."""
    from . import online
    headers = [h for path in args.files for h in read_headers(path, args.delimiter, args.sheet)] + (args.name or [])
    words = online.words_to_look_up(headers, options.abbreviations, options.split_camel)
    if not words:
        print("Every longer word already has an abbreviation, so there is nothing to look up.")
        return
    online.credentials()
    if len(words) > online.DAILY_LIMIT:
        print(f"{len(words)} words have no abbreviation. A free account allows {online.DAILY_LIMIT} lookups a day, so only the first {online.DAILY_LIMIT} are used.")
        words = words[:online.DAILY_LIMIT]
    print(f"These {len(words)} words would be sent to {online.SERVICE}:\n  {', '.join(words)}")
    if _answer("Send them? [y/N] ").lower() not in ("y", "yes"):
        print("Nothing was sent.")
        return
    found, problem = online.suggest(words, lambda i, word: print(f"  {i + 1}/{len(words)} {word}", file=sys.stderr))
    if problem:
        print(f"Stopped early: {problem}", file=sys.stderr)
    picked = {}
    if found:
        print("\nType a number, or your own abbreviation. Press Enter to leave the word as it is.")
    for word, choices in found.items():
        reply = _answer(f"{word}:  " + "  ".join(f"{n}) {c}" for n, c in enumerate(choices, 1)) + "  > ")
        if reply.isdigit():
            if 1 <= int(reply) <= len(choices):
                picked[word] = choices[int(reply) - 1]
            else:
                print("  No such number, so the word stays as it is.")
        elif clean(reply):
            picked[word] = clean(reply)
    if missing := [w for w in words if w not in found]:
        print(f"No suggestions for: {', '.join(missing)}")
    if picked:
        save_abbreviations(args.abbreviations, picked)
        options.abbreviations.update(picked)
        print(f"Added {len(picked)} to {args.abbreviations}")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        from .gui import run
        return run()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.files and not args.name:
        parser.error("give at least one file, or use --name")
    if args.table and len(args.files) != 1:
        parser.error("--table works with one file at a time")
    if args.types and not args.table:
        parser.error("--types needs --table")
    if (args.adf or args.table) and not args.out:
        parser.error("--adf and --table need --out")
    if args.suggest and not args.abbreviations:
        parser.error("--suggest needs --abbreviations, the file to save your picks in; it is created if it doesn't exist")
    if args.delimiter:
        args.delimiter = "\t" if args.delimiter.lower() in ("tab", "\\t") else args.delimiter
        if len(args.delimiter) != 1:
            parser.error("--delimiter must be a single character, or the word tab")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    try:
        options = Options(case="lower" if args.lower else "upper", split_camel=args.split_camel,
                          max_length=args.max_length,
                          abbreviations=choose_abbreviations(
                              args.built_in, load_abbreviations(args.abbreviations)
                              if args.abbreviations and (args.abbreviations.exists() or not args.suggest) else None))
        types = load_types(args.types) if args.types else None
        if args.suggest:
            _suggest(args, options)
    except (FileProblem, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    for text in args.name or []:
        print(standardize([text], options)[0])

    failed = 0
    for path in args.files:
        try:
            headers = read_headers(path, args.delimiter, args.sheet)
            names = standardize(headers, options)
            width = min(max(len(h.replace("\n", " ")) for h in headers), 50)
            print(f"\n{path.name}")
            if args.sheet is None and len(sheets := list_sheets(path)) > 1:
                print(f"  Using sheet '{sheets[0]}'. To use another, add --sheet. Sheets: {', '.join(sheets)}")
            for old, new in zip(headers, names):
                print(f"  {old.replace(chr(10), ' '):<{width}}  ->  {new}")
            if args.out:
                for written in write_outputs(path, headers, names, args.out, delimiter=args.delimiter, sheet=args.sheet,
                                             copy_data=not args.no_data, adf=args.adf, schema=args.schema,
                                             table=args.table, types=types, overwrite=args.overwrite):
                    print(f"  Saved {written}")
        except (FileProblem, OSError) as exc:
            print(f"Error: {path}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0
