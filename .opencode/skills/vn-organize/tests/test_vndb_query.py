import io
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from vndb_query import (CANDIDATE_FIELDS, RELEASE_FIELDS, VN_FIELDS, Client,
                        normalize_id, query_api, validate_response)  # noqa: E402


class VndbQueryTests(unittest.TestCase):
    def test_normalize_id(self):
        for value in ("19073", "v19073", "V19073", " https://vndb.org/v19073/ "):
            self.assertEqual(normalize_id(value), "v19073")
        for value in ("", "v", "v0", "r19073", "title", "https://example.org/v19073"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_id(value)

    def test_search_returns_candidates_without_selection(self):
        client = Mock()
        client.post.return_value = {"results": [{"id": "v1"}, {"id": "v2"}], "more": True}
        result = query_api(client, "search", "Test")
        self.assertEqual(len(result["results"]), 2)
        self.assertFalse(result["complete"])
        self.assertEqual(result["next_page"], 2)
        client.post.assert_called_once_with("vn", {
            "filters": ["search", "=", "Test"], "fields": CANDIDATE_FIELDS,
            "results": 10, "page": 1,
        })

    def test_extended_search_includes_identification_fields(self):
        client = Mock()
        client.post.return_value = {"results": [], "more": False}
        query_api(client, "search", "Test", extended=True)
        fields = client.post.call_args.args[1]["fields"]
        self.assertIn("developers{id,name,original}", fields)
        self.assertIn("olang", fields)

    def test_vn_fields_match_gui(self):
        client = Mock()
        client.post.return_value = {"results": [{"id": "v17"}], "more": False}
        query_api(client, "vn", "17")
        client.post.assert_called_once_with("vn", {"filters": ["id", "=", "v17"],
                                                  "fields": VN_FIELDS})

    def test_empty_vn_is_not_found(self):
        client = Mock()
        client.post.return_value = {"results": [], "more": False}
        with self.assertRaises(LookupError):
            query_api(client, "vn", "17")

    def test_release_pagination_and_gui_filter(self):
        client = Mock()
        client.post.side_effect = [
            {"results": [{"id": "r1"}], "more": True},
            {"results": [{"id": "r2"}], "more": False},
        ]
        result = query_api(client, "releases", "17")
        self.assertTrue(result["complete"])
        self.assertEqual(result["pages_fetched"], 2)
        self.assertEqual([r["id"] for r in result["results"]], ["r1", "r2"])
        first_payload = client.post.call_args_list[0].args[1]
        self.assertEqual(first_payload["filters"], ["vn", "=", ["id", "=", "v17"]])
        self.assertEqual(first_payload["fields"], RELEASE_FIELDS)
        self.assertEqual(client.post.call_args_list[1].args[1]["page"], 2)

    def test_page_limit_is_explicitly_incomplete(self):
        client = Mock()
        client.post.return_value = {"results": [{"id": "r1"}], "more": True}
        result = query_api(client, "releases", "17", max_pages=1)
        self.assertFalse(result["complete"])
        self.assertEqual(result["next_page"], 2)

    def test_skipping_prior_pages_is_not_a_complete_collection(self):
        client = Mock()
        client.post.return_value = {"results": [{"id": "r2"}], "more": False}
        result = query_api(client, "releases", "17", page=2)
        self.assertFalse(result["complete"])
        self.assertFalse(result["more"])
        self.assertEqual(result["start_page"], 2)
        self.assertIsNone(result["next_page"])

    def test_extended_fields(self):
        client = Mock()
        client.post.return_value = {"results": [], "more": False}
        query_api(client, "releases", "17", extended=True)
        fields = client.post.call_args.args[1]["fields"]
        self.assertIn("vns{id,title,rtype}", fields)
        self.assertIn("languages{mtl,main,title}", fields)

    def test_invalid_responses(self):
        for data in ({}, {"results": [], "more": "false"},
                     {"results": [], "more": True}, {"results": [1], "more": False}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                validate_response(data)

    def test_socks_is_rejected(self):
        with self.assertRaises(ValueError):
            Client(proxy="socks5://127.0.0.1:8080")

    def test_429_retries_but_does_not_hammer(self):
        client = Client(interval=0)
        error = urllib.error.HTTPError("url", 429, "throttled", {"Retry-After": "3"},
                                       io.BytesIO(b"throttled"))
        client.opener = Mock()
        client.opener.open.side_effect = [error, io.BytesIO(b'{"results": [], "more": false}')]
        with patch("vndb_query.time.sleep") as sleep:
            result = client.post("vn", {"filters": []})
        self.assertEqual(result["results"], [])
        sleep.assert_any_call(3.0)
        self.assertEqual(client.opener.open.call_count, 2)

    def test_400_does_not_retry(self):
        client = Client()
        client.opener = Mock()
        client.opener.open.side_effect = urllib.error.HTTPError(
            "url", 400, "bad fields", {}, io.BytesIO(b"bad fields")
        )
        with self.assertRaisesRegex(RuntimeError, "400"):
            client.post("vn", {})
        self.assertEqual(client.opener.open.call_count, 1)

    def test_long_retry_after_stops(self):
        client = Client()
        client.opener = Mock()
        client.opener.open.side_effect = urllib.error.HTTPError(
            "url", 429, "wait", {"Retry-After": "300"}, io.BytesIO(b"wait")
        )
        with patch("vndb_query.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "300"):
                client.post("vn", {})
            sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
