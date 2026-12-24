import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import openpyxl
from openpyxl.worksheet.table import Table

from header_standardizer.cli import main
from header_standardizer.core import Options, clean, standardize
from header_standardizer.files import detect_delimiter, BUILT_IN, FileProblem, choose_abbreviations, load_abbreviations, load_types, read_headers, rename_sql, types_sql, write_outputs

SAME_MEANING = {"ACCT", "ALT", "AMT", "ASN", "BKORD", "CALC", "CERT", "CNCLD", "CORP", "CTRY", "DESC", "DOB", "DTTM", "EST",
                "FOB", "HIST", "ID", "INCL", "NUM", "PCT", "PU", "QTY", "QUOT", "TS", "TTL", "UOM", "WHSE"}
SAMPLES = Path(__file__).resolve().parent.parent / "samples"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def file(self, name, data):
        path = self.dir / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path


class Reading(Base):
    def test_encodings(self):
        for i, enc in enumerate(("utf-8", "utf-8-sig", "utf-16", "cp1252")):
            self.assertEqual(read_headers(self.file(f"{i}.csv", "Größe,Id\n1,2\n".encode(enc))), ["Größe", "Id"], enc)

    def test_separators(self):
        self.assertEqual(read_headers(self.file("a.csv", '"Last, First";Age\n')), ["Last, First", "Age"])
        self.assertEqual(read_headers(self.file("b.txt", "A|B\n")), ["A", "B"])
        self.assertEqual(read_headers(self.file("c.tsv", "A,x\tB\n")), ["A,x", "B"])

    def test_repeated_and_blank_headers_are_reported_as_written(self):
        self.assertEqual(read_headers(self.file("a.csv", "A,A,,B\n")), ["A", "A", "", "B"])

    def test_clear_errors(self):
        for name, data in (("a.xls", b"x"), ("a.pdf", b"x"), ("empty.csv", b""), ("bad.xlsx", b"x")):
            with self.assertRaises(FileProblem):
                read_headers(self.file(name, data))


    def test_lower_case_names_stay_within_the_maximum_length(self):
        names = standardize(["\u0130STANBUL KODU", "\u0130STANBUL NO"], Options(case="lower", max_length=8))
        self.assertLessEqual(max(map(len, names)), 8)
        self.assertEqual(len(set(names)), 2)

    def test_separator_with_a_line_break_in_a_header(self):
        path = self.file("a.csv", '"Order\r\nNumber";Customer;"Total, USD"\r\n1;Ann;12,50\r\n')
        self.assertEqual(detect_delimiter(path, "utf-8"), ";")
        path = self.file("b.csv", 'Pipe 5" long;Name;Size\n' + "1,1;a;b\n" * 200)
        self.assertEqual(detect_delimiter(path, "utf-8"), ";")


class Writing(Base):
    def test_text_copy_changes_only_the_header(self):
        body = 'x,"two\r\nlines"\r\n"1,5",é\r\n'
        src = self.file("in.csv", ('"First\r\nName",Order #\r\n' + body).encode("cp1252"))
        headers = read_headers(src)
        write_outputs(src, headers, standardize(headers), self.dir / "out")
        self.assertEqual((self.dir / "out/in/in_clean.csv").read_bytes(), ("FIRST_NAME,ORDER_NUM\r\n" + body).encode("cp1252"))

    def test_separator_is_kept(self):
        src = self.file("in.txt", "A b|C d\n1|2\n")
        write_outputs(src, ["A b", "C d"], ["A_B", "C_D"], self.dir / "out")
        self.assertEqual((self.dir / "out/in/in_clean.txt").read_text(), "A_B|C_D\n1|2\n")

    def test_excel_copy_and_table_headers(self):
        book = openpyxl.Workbook()
        book.active.append(["skip"])
        ws = book.create_sheet("Data")
        ws.append(["Order #", "Total Cost"])
        ws.append([1, 2.5])
        ws.add_table(Table(displayName="T1", ref="A1:B2"))
        src = self.dir / "in.xlsx"
        book.save(src)
        headers = read_headers(src, sheet="Data")
        write_outputs(src, headers, standardize(headers), self.dir / "out", sheet="Data")
        ws = openpyxl.load_workbook(self.dir / "out/in/in_clean.xlsx")["Data"]
        self.assertEqual([[c.value for c in r] for r in ws.iter_rows()], [["ORDER_NUM", "TOTAL_COST"], [1, 2.5]])
        self.assertEqual([c.name for c in ws.tables["T1"].tableColumns], ["ORDER_NUM", "TOTAL_COST"])

    def test_existing_results_are_not_replaced_unless_asked(self):
        src = self.file("in.csv", "A b\n1\n")
        write_outputs(src, ["A b"], ["A_B"], self.dir)
        with self.assertRaises(FileProblem):
            write_outputs(src, ["A b"], ["X"], self.dir)
        write_outputs(src, ["A b"], ["X"], self.dir, overwrite=True)
        self.assertEqual((self.dir / "in/in_clean.csv").read_text(), "X\n1\n")
        self.assertEqual(src.read_text(), "A b\n1\n")

    def test_adf_mapping(self):
        src = self.file("in.csv", "A b\n")
        write_outputs(src, ["A b"], ["A_B"], self.dir, adf=True)
        data = json.loads((self.dir / "in/in_adf_mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(data["type"], "TabularTranslator")
        self.assertEqual(data["mappings"][0]["source"]["name"], "A b")
        self.assertEqual(data["mappings"][0]["sink"]["name"], "A_B")


    def test_excel_copy_with_merged_headers(self):
        book = openpyxl.Workbook()
        book.active.append(["Order", None, "Qty"])
        book.active.append([1, 2, 3])
        book.active.append(["x", "y", None])
        book.active.merge_cells("A1:B1")
        book.active.merge_cells("B3:C3")
        source = self.dir / "merged.xlsx"
        book.save(source)
        write_outputs(source, ["Order", "", "Qty"], ["ORDER", "COLUMN_2", "QTY"], self.dir)
        sheet = openpyxl.load_workbook(self.dir / "merged/merged_clean.xlsx").active
        self.assertEqual([c.value for c in sheet[1]], ["ORDER", "COLUMN_2", "QTY"])
        self.assertEqual([str(r) for r in sheet.merged_cells.ranges], ["B3:C3"])


class Sql(Base):
    def test_names_are_quoted(self):
        sql = rename_sql(["O'Neil ]x"], ["ONEIL_X"], "dbo", "T]; DROP TABLE U--")
        self.assertIn("EXEC sp_rename N'[dbo].[T]]; DROP TABLE U--].[O''Neil ]]x]', N'ONEIL_X', 'COLUMN';", sql)

    def test_swapped_names_go_through_temporary_names(self):
        sql = rename_sql(["A", "B"], ["B", "C"], "dbo", "T")
        self.assertEqual(sql.count("EXEC sp_rename"), 4)
        self.assertLess(sql.index("__rename_2"), sql.index("N'B'"))

    def test_types(self):
        types = load_types(self.file("t.csv", 'Column,Type\nPrice,"decimal(10, 2)"\n'))
        self.assertIn("ALTER TABLE [dbo].[T] ALTER COLUMN [PRC] decimal(10, 2) NULL;", types_sql(["Price"], ["PRC"], types, "dbo", "T"))
        with self.assertRaises(FileProblem):
            load_types(self.file("bad.csv", "Column,Type\nA,int; DROP TABLE x\n"))

    def test_abbreviation_file(self):
        self.assertEqual(load_abbreviations(self.file("a.csv", b"\xef\xbb\xbfword,ABBREVIATION\nNumber,NUM\n,\n")), {"Number": "NUM"})
        with self.assertRaises(FileProblem):
            load_abbreviations(self.file("b.csv", "x,y\n1,2\n"))

    def test_your_own_entries_win_over_the_built_in_list(self):
        own = load_abbreviations(self.file("own.csv", "Word,Abbreviation\nquantity,QNT\nName,\n"))
        names = standardize(["Customer Quantity", "Names", "Customers"], Options(abbreviations=choose_abbreviations(True, own)))
        self.assertEqual(names, ["CUST_QNT", "NAMES", "CUST"])

    def test_built_in_list_is_sound(self):
        with open(BUILT_IN, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        words = [clean(r["Word"]) for r in rows]
        self.assertEqual(len(words), len(set(words)), "a word is listed twice")
        # Different words may share an abbreviation only when they mean the same thing.
        same = {}
        for r in rows:
            self.assertRegex(r["Abbreviation"], r"^[A-Z0-9_]+$")
            same.setdefault(r["Abbreviation"], set()).add(clean(r["Word"]))
        shared = {a: w for a, w in same.items() if len(w) > 1}
        for abbreviation, group in shared.items():
            self.assertIn(abbreviation, SAME_MEANING, f"{group} would become the same name")
        # Running the tool on its own result must change nothing.
        options = Options(abbreviations=choose_abbreviations(True))
        for r in rows:
            once = standardize([r["Word"]], options)
            self.assertEqual(once, [r["Abbreviation"]])
            self.assertEqual(standardize(once, options), once)


class CommandLine(Base):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def test_single_name(self):
        self.assertEqual(self.run_cli("--name", "Order #")[:2], (0, "ORDER_NUM\n"))

    def test_sample_with_everything(self):
        code, out, _ = self.run_cli(SAMPLES / "orders.csv", "-b", "-a", SAMPLES / "abbreviations.csv", "-o", self.dir, "--adf",
                                    "--table", "Orders", "--types", SAMPLES / "types.csv")
        self.assertEqual(code, 0)
        self.assertEqual(len(list((self.dir / "orders").iterdir())), 5)
        with open(self.dir / "orders/orders_clean.csv", encoding="utf-8-sig", newline="") as f:
            self.assertEqual(next(csv.reader(f))[:3], ["ORD_NUM", "CUST_NAME", "DOB"])

    def test_built_in_list(self):
        code, out, _ = self.run_cli("--built-in", "--name", "Bill of Lading Number", "--name", "Less-Than-Truckload Carrier Name")
        self.assertEqual((code, out.split()), (0, ["BOL_NUM", "LTL_CARR_NM"]))

    def test_one_bad_file_does_not_stop_the_rest(self):
        code, out, err = self.run_cli(self.dir / "missing.csv", self.file("ok.csv", "A b\n"))
        self.assertEqual(code, 1)
        self.assertIn("A_B", out)
        self.assertIn("missing.csv", err)


if __name__ == "__main__":
    unittest.main()
