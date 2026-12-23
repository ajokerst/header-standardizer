import unittest

from header_standardizer.core import Options, clean, find_problems, make_unique, standardize


class Names(unittest.TestCase):
    def one(self, text, **kw):
        return standardize([text], Options(**kw))[0]

    def test_symbols_and_spaces(self):
        for text, expected in {"Order #": "ORDER_NUM", "Unit Price ($)": "UNIT_PRICE", "Discount %": "DISCOUNT_PCT",
                               " a -- b / c ": "A_B_C", "Order\r\nDate": "ORDER_DATE", "Tab\tName": "TAB_NAME",
                               "Customer\u2019s Name": "CUSTOMERS_NAME", "\ufeffId": "ID", "A,B;C": "A_B_C"}.items():
            self.assertEqual(self.one(text), expected, text)

    def test_camel_case_is_optional(self):
        self.assertEqual(self.one("customerName"), "CUSTOMERNAME")
        self.assertEqual(self.one("customerName", split_camel=True), "CUSTOMER_NAME")
        self.assertEqual(self.one("HTTPServerID", split_camel=True), "HTTP_SERVER_ID")

    def test_other_languages_are_kept(self):
        self.assertEqual(self.one("Größe"), clean("Größe"))
        self.assertEqual(self.one("数量"), "数量")

    def test_abbreviations_match_whole_words(self):
        abbr = {"Number": "NUM", "Date": "DT"}
        self.assertEqual(self.one("Order Number", abbreviations=abbr), "ORDER_NUM")
        self.assertEqual(self.one("Numbered Update", abbreviations=abbr), "NUMBERED_UPDATE")

    def test_longest_phrase_wins_and_results_are_not_replaced_again(self):
        abbr = {"Date": "DT", "Date of Birth": "DOB", "Total": "Sum", "Sum": "S"}
        self.assertEqual(self.one("Date of Birth", abbreviations=abbr), "DOB")
        self.assertEqual(self.one("Total Date", abbreviations=abbr), "SUM_DT")

    def test_plurals_and_switched_off_words(self):
        abbr = {"Category": "CAT", "Address": "ADDR", "Day": "DY", "Unit": "UN", "UNIT": ""}
        self.assertEqual(standardize(["Categories", "Addresses", "Days", "Units", "Unit"], Options(abbreviations=abbr)),
                         ["CAT", "ADDR", "DY", "UNITS", "UNIT"])

    def test_blank_headers_get_a_name(self):
        self.assertEqual(standardize(["A", "", "???", None]), ["A", "COLUMN_2", "COLUMN_3", "COLUMN_4"])

    def test_lower_case(self):
        self.assertEqual(standardize(["A b", "A B"], Options(case="lower")), ["a_b", "a_b_2"])


class Unique(unittest.TestCase):
    def test_never_collides_with_a_real_column(self):
        self.assertEqual(make_unique(["A", "A", "A_2"]), ["A", "A_3", "A_2"])
        for names in (["A", "A_2", "A", "A_2", "A"], ["X"] * 12, ["A_2", "A", "A", "a"]):
            result = make_unique(names)
            self.assertEqual(len({n.upper() for n in result}), len(names), result)

    def test_length_limit_includes_the_number(self):
        result = make_unique(["LONGNAME_ONE", "LONGNAME_TWO"], 8)
        self.assertEqual(len(set(result)), 2)
        self.assertTrue(all(len(n) <= 8 for n in result))


class Problems(unittest.TestCase):
    def test_hand_edited_names(self):
        self.assertEqual(find_problems(["A", "B"]), [])
        self.assertEqual(len(find_problems(["A", "a", " ", "x" * 129])), 3)


if __name__ == "__main__":
    unittest.main()
