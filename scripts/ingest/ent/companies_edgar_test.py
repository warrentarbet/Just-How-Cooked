#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import companies_edgar as edgar
from lib import net, paths, stage

TICKERS = {
    "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    "1": {"cik_str": 1652044, "ticker": "GOOGL", "title": "Alphabet Inc."},
    "2": {"cik_str": 1652044, "ticker": "GOOG", "title": "Alphabet Inc."},
    "3": {"cik_str": 27904, "ticker": "DAL", "title": "DELTA AIR LINES, INC."},
    "4": {"cik_str": 999001, "ticker": "DLTA", "title": "Delta Apparel, Inc"},
    "5": {"cik_str": 1018724, "ticker": "AMZN", "title": "AMAZON COM INC"},
}
TICKERS_EXCHANGE = {"fields": ["cik", "name", "ticker", "exchange"], "data": [[320193, "Apple Inc.", "AAPL", "Nasdaq"], [27904, "DELTA AIR LINES, INC.", "DAL", "NYSE"]]}
SUBMISSIONS = {
    "cik": "320193", "entityType": "operating", "sic": "3571", "sicDescription": "Electronic Computers", "name": "Apple Inc.", "tickers": ["AAPL"], "exchanges": ["Nasdaq"],
    "ein": "942404110", "category": "Large accelerated filer", "fiscalYearEnd": "0926", "stateOfIncorporation": "CA",
    "addresses": {"mailing": {"street1": "ONE APPLE PARK WAY", "city": "CUPERTINO", "stateOrCountry": "CA", "zipCode": "95014"}, "business": {"street1": "ONE APPLE PARK WAY", "city": "CUPERTINO", "stateOrCountry": "CA", "zipCode": "95014"}},
    "formerNames": [{"name": "APPLE COMPUTER INC", "from": "1994-01-26T00:00:00.000Z", "to": "2007-01-04T00:00:00.000Z"}],
    "filings": {"recent": {
        "accessionNumber": ["0000320193-26-000010", "0000320193-26-000007", "0000320193-25-000123"],
        "filingDate": ["2026-05-02", "2026-02-11", "2025-11-01"],
        "reportDate": ["2026-05-01", "2026-02-10", "2025-09-27"],
        "form": ["8-K", "8-K", "10-K"],
        "items": ["2.02,9.01", "2.05,7.01", ""],
        "primaryDocument": ["a8k.htm", "b8k.htm", "aapl-20250927.htm"],
    }, "files": []},
}
FACTS = {
    "cik": 320193, "entityName": "Apple Inc.",
    "facts": {
        "dei": {"EntityNumberOfEmployees": {"label": "Entity Number of Employees", "units": {"pure": [
            {"end": "2024-09-28", "val": 164000, "accn": "0000320193-24-000123", "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2024-11-01"},
            {"end": "2025-09-27", "val": 166000, "accn": "0000320193-25-000123", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-11-01"},
        ]}}},
        "us-gaap": {
            "RestructuringCharges": {"units": {"USD": [
                {"start": "2024-09-29", "end": "2025-09-27", "val": 250000000, "accn": "0000320193-25-000123", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-11-01"},
                {"start": "2025-06-29", "end": "2025-09-27", "val": 90000000, "accn": "0000320193-25-000123", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-11-01"},
                {"start": "2025-03-30", "end": "2025-06-28", "val": 60000000, "accn": "0000320193-25-000090", "fy": 2025, "fp": "Q3", "form": "10-Q", "filed": "2025-08-01"},
            ]}},
            "Revenues": {"units": {"USD": [
                {"start": "2023-10-01", "end": "2024-09-28", "val": 391035000000, "accn": "0000320193-24-000123", "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2024-11-01"},
                {"start": "2023-10-01", "end": "2024-09-28", "val": 391035000001, "accn": "0000320193-25-000123", "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-11-01"},
            ]}},
        },
    },
}
SEARCH = {"took": 12, "hits": {"total": {"value": 2, "relation": "eq"}, "hits": [
    {"_id": "0000320193-26-000007:b8k.htm", "_source": {"ciks": ["0000320193"], "display_names": ["Apple Inc.  (AAPL)  (CIK 0000320193)"], "form": "8-K", "file_date": "2026-02-11", "adsh": "0000320193-26-000007", "items": ["2.05", "7.01"]}},
    {"_id": "0000320193-25-000123:aapl-20250927.htm", "_source": {"ciks": ["0000320193"], "display_names": ["Apple Inc.  (AAPL)  (CIK 0000320193)"], "form": "10-K", "file_date": "2025-11-01", "adsh": "0000320193-25-000123"}},
]}}


class Parsers(unittest.TestCase):
    def test_tickers_merge_share_classes_and_exchange(self):
        tickers = edgar.parse_tickers(TICKERS, TICKERS_EXCHANGE)
        self.assertEqual(tickers[1652044]["tickers"], ["GOOGL", "GOOG"])
        self.assertEqual(tickers[320193]["exchange"], "Nasdaq")
        self.assertEqual(len(tickers), 5)

    def test_tickers_ignore_malformed_rows(self):
        self.assertEqual(edgar.parse_tickers({"0": {"cik_str": "x"}, "1": "junk", "2": {"cik_str": 5, "ticker": None, "title": None}})[5]["tickers"], [])

    def test_submissions_identity_and_filings(self):
        parsed = edgar.parse_submissions(SUBMISSIONS)
        identity = parsed["identity"]
        self.assertEqual((identity["cik"], identity["sic"], identity["hq_state"], identity["hq_city"], identity["ein"]), (320193, "3571", "CA", "Cupertino", "942404110"))
        self.assertEqual(identity["former_names"], ["APPLE COMPUTER INC"])
        self.assertEqual(len(parsed["filings"]), 3)
        events = edgar.restructuring_events(parsed["filings"])
        self.assertEqual([e["accession"] for e in events], ["0000320193-26-000007"])

    def test_submissions_foreign_address_has_no_state(self):
        payload = dict(SUBMISSIONS, addresses={"business": {"stateOrCountry": "Ontario, Canada"}})
        self.assertEqual(edgar.parse_submissions(payload)["identity"]["hq_state"], "")

    def test_submissions_rejects_garbage(self):
        self.assertIsNone(edgar.parse_submissions([]))
        self.assertIsNone(edgar.parse_submissions({"cik": "abc"}))

    def test_companyfacts_keeps_annual_values_and_latest_filing(self):
        facts = edgar.parse_companyfacts(FACTS)
        by = {(f["fact"], f["period_end"]): f for f in facts}
        self.assertEqual(by[("employees", "2025-09-27")]["value"], 166000)
        self.assertEqual(by[("restructuring_charges", "2025-09-27")]["value"], 250000000)
        self.assertEqual(by[("revenue", "2024-09-28")]["value"], 391035000001)
        self.assertEqual(sum(1 for f in facts if f["fact"] == "restructuring_charges"), 1)

    def test_companyfacts_empty(self):
        self.assertEqual(edgar.parse_companyfacts({}), [])
        self.assertEqual(edgar.parse_companyfacts(None), [])

    def test_slim_companyfacts_parses_the_same(self):
        padded = {"cik": FACTS["cik"], "entityName": FACTS["entityName"], "facts": {"dei": dict(FACTS["facts"]["dei"]), "us-gaap": dict(FACTS["facts"]["us-gaap"], Assets={"units": {"USD": [{"end": "2025-09-27", "val": 1}]}})}}
        slim = edgar.slim_companyfacts(padded)
        self.assertNotIn("Assets", slim["facts"]["us-gaap"])
        self.assertTrue(slim["slim"])
        self.assertEqual(edgar.parse_companyfacts(slim), edgar.parse_companyfacts(FACTS))

    def test_slim_companyfacts_of_garbage_is_empty(self):
        self.assertEqual(edgar.slim_companyfacts("<html>"), {})
        self.assertEqual(edgar.parse_companyfacts(edgar.slim_companyfacts({"facts": None})), [])

    def test_slim_submissions_keeps_identity_and_filings(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory(dir=paths.source_dir("_tests")) as directory:
            path = os.path.join(directory, "submission.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(dict(SUBMISSIONS, filings={"recent": dict(SUBMISSIONS["filings"]["recent"], size=[1, 2, 3], isXBRL=[0, 0, 1]), "files": [{"name": "more.json"}]}), handle)
            self.assertTrue(edgar.slim_submissions(path))
            self.assertFalse(edgar.slim_submissions(path))
            with open(path, "r", encoding="utf-8") as handle:
                slim = json.load(handle)
            self.assertNotIn("size", slim["filings"]["recent"])
            self.assertEqual(edgar.parse_submissions(slim), edgar.parse_submissions(SUBMISSIONS))
        if not os.listdir(paths.source_dir("_tests")):
            os.rmdir(paths.source_dir("_tests"))

    def test_search_hits(self):
        parsed = edgar.parse_search(SEARCH)
        self.assertEqual(parsed["total"], 2)
        self.assertEqual(parsed["hits"][0]["ciks"], [320193])
        self.assertEqual(parsed["hits"][0]["names"], ["Apple Inc.  (AAPL)"])
        self.assertEqual(edgar.parse_search({"hits": {"total": 0, "hits": []}})["total"], 0)
        self.assertEqual(edgar.parse_search({})["total"], 0)


class Matching(unittest.TestCase):
    def setUp(self):
        self.tickers = edgar.parse_tickers(TICKERS, TICKERS_EXCHANGE)

    def match(self, name, aliases):
        from lib.norm import normalize
        return edgar.match_companies([{"norm": normalize(name), "name": name, "aliases": aliases}], self.tickers).get(normalize(name))

    def test_name_and_ticker_agree(self):
        hit = self.match("Apple", ["AAPL", "Apple Inc"])
        self.assertEqual((hit["cik"], hit["confidence"]), (320193, 0.99))

    def test_name_only(self):
        hit = self.match("Delta Air Lines", ["Delta"])
        self.assertEqual((hit["cik"], hit["confidence"]), (27904, 0.93))

    def test_single_word_alias_never_matches_by_name(self):
        self.assertIsNone(self.match("Delta Faucet", ["Delta"]))

    def test_ticker_needs_matching_first_word(self):
        hit = self.match("Amazon", ["AMZN"])
        self.assertEqual((hit["cik"], hit["confidence"]), (1018724, 0.9))
        self.assertIsNone(self.match("Rainforest Cafe", ["AMZN"]))

    def test_ticker_and_name_alias(self):
        hit = self.match("Google", ["Alphabet", "GOOGL", "Google LLC"])
        self.assertEqual((hit["cik"], hit["confidence"]), (1652044, 0.97))

    def test_conflicting_name_and_ticker_is_no_match(self):
        self.assertIsNone(self.match("Delta Air Lines", ["DLTA"]))


class Gate(unittest.TestCase):
    def test_no_request_without_declared_contact(self):
        if os.path.exists(paths.SEC_GATE):
            self.skipTest("the declared contact file exists on this box")
        calls = []
        original = (net.download, stage.write_csv, stage.register)
        net.download = lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("network used"))
        stage.write_csv = lambda *a, **k: 0
        stage.register = lambda *a, **k: None
        try:
            self.assertIn("declared contact", edgar.gated())
            self.assertEqual(edgar.run(), 0)
            with self.assertRaises(net.Gated):
                net.fetch("https://data.sec.gov/submissions/CIK0000320193.json", "/tmp/never-written.json")
        finally:
            net.download, stage.write_csv, stage.register = original
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
