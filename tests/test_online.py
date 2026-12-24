"""The online lookup, with made-up answers. These tests never use the network."""
import io
import json
import os
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from header_standardizer import online
from header_standardizer.cli import main
from header_standardizer.files import FileProblem, load_abbreviations, save_abbreviations

from .test_files import Base

KEYS = {"STANDS4_UID": "uid-4711", "STANDS4_TOKEN": "secret-token"}


def reply(*pairs):
    return {"results": {"result": [{"term": t, "definition": d, "category": "x"} for t, d in pairs]}}


class Words(unittest.TestCase):
    def test_only_words_without_an_abbreviation(self):
        found = online.words_to_look_up(["Warehouse Zone", "Customer Name", "zone 12", "WHSE Pallets", "Keep It", "Order2", None],
                                        {"Customer": "CUST", "Name": "NM", "Keep": ""})
        self.assertEqual(found, ["WAREHOUSE", "ZONE", "PALLETS"])

    def test_words_inside_a_phrase_are_covered(self):
        self.assertEqual(online.words_to_look_up(["Bill of Lading Carrier"], {"Bill of Lading": "BOL"}), ["CARRIER"])


class Answers(unittest.TestCase):
    def test_same_meaning_only_and_best_first(self):
        answer = reply(("XQ", "Warehouse"), ("whse", "Warehouse"), ("WMS", "Warehouse Management System"), ("W.H.", "warehouses"),
                       ("WHSE", "Warehouse"), ("W", "Warehouse"), ("Warehouse", "Warehouse"))
        self.assertEqual(online.options_for("WAREHOUSE", answer), ["WHSE", "WH", "XQ"])

    def test_one_or_no_result(self):
        one = {"results": {"result": {"term": "PLT", "definition": "Pallet", "category": "x"}}}
        self.assertEqual(online.options_for("PALLET", one), ["PLT"])
        for empty in ({}, [], None, {"results": None}, {"results": []}, {"results": {"result": None}}, {"results": {"result": [{"term": None}]}}):
            self.assertEqual(online.options_for("PALLET", empty), [])


@mock.patch.dict(os.environ, KEYS)
class Requests(unittest.TestCase):
    def opener(self, **kwargs):
        opener = mock.Mock()
        opener.open = mock.Mock(**kwargs)
        return mock.patch.object(online.urllib.request, "build_opener", return_value=opener), opener.open

    def test_the_request(self):
        patch, opened = self.opener(return_value=io.BytesIO(json.dumps(reply(("WHSE", "Warehouse"))).encode()))
        with patch:
            self.assertEqual(online.suggest(["WAREHOUSE"]), ({"WAREHOUSE": ["WHSE"]}, ""))
        url = opened.call_args.args[0].full_url
        self.assertTrue(url.startswith("https://www.stands4.com/services/v2/abbr.php?"))
        for part in ("term=warehouse", "searchtype=r", "format=json", "uid=uid-4711"):
            self.assertIn(part, url)

    def test_errors_never_show_the_token(self):
        url = "https://x/?tokenid=secret-token"
        for error in (urllib.error.HTTPError(url, 403, url, {}, None), urllib.error.URLError(url), TimeoutError(url)):
            patch, _ = self.opener(side_effect=error)
            with patch:
                found, problem = online.suggest(["WAREHOUSE"])
            self.assertEqual(found, {})
            self.assertTrue(problem)
            self.assertNotIn("secret", problem)
        for body in (b"<html>", b'{"error":"Invalid token secret-token"}'):
            patch, _ = self.opener(return_value=io.BytesIO(body))
            with patch:
                problem = online.suggest(["WAREHOUSE"])[1]
            self.assertTrue(problem)
            self.assertNotIn("secret", problem)

    def test_keeps_what_it_has_and_stays_within_the_limit(self):
        with mock.patch.object(online, "_ask", side_effect=[reply(("AA", "ALPHA")), FileProblem("limit")]):
            self.assertEqual(online.suggest(["ALPHA", "BETA", "GAMMA"], pause=0), ({"ALPHA": ["AA"]}, "limit"))
        with mock.patch.object(online, "_ask", return_value={}) as ask:
            online.suggest(["WORD"] * 150, pause=0)
        self.assertEqual(ask.call_count, 100)

    def test_redirects_are_not_followed(self):
        self.assertIsNone(online._NoRedirect().redirect_request(None, None, 302, "", {}, "https://elsewhere"))


class Saving(Base):
    def test_new_file(self):
        path = self.dir / "mine.csv"
        save_abbreviations(path, {"WAREHOUSE": "WHSE"})
        self.assertEqual(load_abbreviations(path), {"WAREHOUSE": "WHSE"})

    def test_existing_content_stays(self):
        old = "Note;Abbreviation;Word\r\n;NUM;Number\r\nkeep;;Name"
        path = self.file("mine.csv", old)
        save_abbreviations(path, {"ZONE": "ZN"})
        self.assertEqual(path.read_bytes().decode(), old + "\r\n;ZN;ZONE\r\n")

    def test_another_kind_of_file_is_refused(self):
        path = self.file("data.csv", "a,b\n1,2\n")
        with self.assertRaises(FileProblem):
            save_abbreviations(path, {"ZONE": "ZN"})
        self.assertEqual(path.read_text(), "a,b\n1,2\n")


class CommandLine(Base):
    def run_cli(self, answers, keys=KEYS, **ask):
        path, out, err = self.dir / "mine.csv", io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, keys), mock.patch("builtins.input", side_effect=answers), mock.patch.object(online.time, "sleep"), \
                mock.patch.object(online, "_ask", **ask) as asked, redirect_stdout(out), redirect_stderr(err):
            code = main(["--name", "Warehouse Zone Pallet", "--suggest", "-a", str(path)])
        return code, out.getvalue(), err.getvalue(), asked, path

    def test_nothing_is_sent_without_a_yes(self):
        for answers in ([""], ["n"], EOFError):
            code, out, _, asked, path = self.run_cli(answers)
            self.assertEqual(code, 0)
            self.assertIn("WAREHOUSE, ZONE, PALLET", out)
            self.assertIn("Nothing was sent", out)
            asked.assert_not_called()
            self.assertFalse(path.exists())

    def test_picks_are_saved_and_used(self):
        answers = [reply(("WH", "Warehouse"), ("WHSE", "Warehouse")), reply(("ZN", "Zone")), reply(("PLT", "Pallet"))]
        code, out, _, _, path = self.run_cli(["y", "2", "", "pal"], side_effect=answers)
        self.assertEqual(code, 0)
        self.assertEqual(load_abbreviations(path), {"WAREHOUSE": "WHSE", "PALLET": "PAL"})
        self.assertEqual(out.splitlines()[-1], "WHSE_ZONE_PAL")

    def test_missing_credentials(self):
        code, _, err, asked, _ = self.run_cli([], keys={"STANDS4_UID": "", "STANDS4_TOKEN": ""})
        self.assertEqual(code, 2)
        self.assertIn("STANDS4_TOKEN", err)
        asked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
