import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import bulk_vnid_preview as bulk  # noqa: E402
import recheck_vnid_candidates as recheck  # noqa: E402


def response(*results, more=False):
    return {"results": list(results), "more": more}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.root = self.directory / "Game"
        self.root.mkdir()

    def run_main(self, module, args, client):
        with patch.object(module, "Client", return_value=client), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return module.main(args)

    def bulk_args(self, count):
        for index in range(count):
            (self.root / f"Test{index:02}").mkdir()
        return ["--root", str(self.root), "--all",
                "--output", str(self.directory / "preview.json"),
                "--progress", str(self.directory / "progress.json")]

    def recheck_args(self, count):
        source = self.directory / "input.json"
        source.write_text(json.dumps({"items": [
            {"source": f"Test{index:02}", "query": f"Test{index:02}", "status": "not_found"}
            for index in range(count)
        ]}), encoding="utf-8")
        return ["--input", str(source),
                "--output", str(self.directory / "preview.json"),
                "--progress", str(self.directory / "progress.json")]

    def progress(self):
        return json.loads((self.directory / "progress.json").read_text(encoding="utf-8"))

    def test_bulk_resume_retries_failed_items_before_unvisited(self):
        args = self.bulk_args(6)
        client = Mock()
        client.post.side_effect = RuntimeError("offline")
        self.assertEqual(self.run_main(bulk, args, client), 1)
        self.assertEqual(self.progress()["processed"], 5)
        resumed = Mock()
        resumed.post.return_value = response()
        self.assertEqual(self.run_main(bulk, args + ["--resume"], resumed), 0)
        queries = [call.args[1]["filters"][2] for call in resumed.post.call_args_list]
        self.assertEqual(queries, [f"Test{index:02}" for index in range(6)])
        data = self.progress()
        self.assertTrue(data["complete"])
        self.assertEqual(data["summary"], {"not_found": 6})
        self.assertEqual(data["errors"], [])
        self.assertNotIn("paused", data)

    def test_failed_request_is_not_complete_even_if_last_item(self):
        for module in (bulk, recheck):
            with self.subTest(module=module.__name__):
                args = self.bulk_args(1) if module is bulk else self.recheck_args(1)
                client = Mock()
                client.post.side_effect = RuntimeError("offline")
                self.assertEqual(self.run_main(module, args, client), 1)
                self.assertTrue(self.progress()["traversal_complete"])
                self.assertFalse(self.progress()["complete"])
                resumed = Mock()
                resumed.post.return_value = response()
                self.assertEqual(self.run_main(module, args + ["--resume"], resumed), 0)
                self.assertEqual(resumed.post.call_count, 1)
                self.assertTrue(self.progress()["complete"])
                self.assertNotIn("error", self.progress()["items"][0])
                (self.directory / "progress.json").unlink()
                (self.directory / "preview.json").unlink()

    def test_interrupt_saves_each_item_and_resumes_without_repeating_success(self):
        for module in (bulk, recheck):
            with self.subTest(module=module.__name__):
                args = self.bulk_args(11) if module is bulk else self.recheck_args(11)
                client = Mock()
                client.post.side_effect = [response(), response(), KeyboardInterrupt()]
                self.assertEqual(self.run_main(module, args, client), 130)
                self.assertEqual(self.progress()["processed"], 2)
                self.assertFalse(self.progress()["complete"])
                resumed = Mock()
                resumed.post.return_value = response()
                self.assertEqual(self.run_main(module, args + ["--resume"], resumed), 0)
                self.assertEqual(resumed.post.call_count, 9)
                self.assertEqual(resumed.post.call_args_list[0].args[1]["filters"][2], "Test02")
                self.assertTrue(self.progress()["complete"])
                (self.directory / "progress.json").unlink()
                (self.directory / "preview.json").unlink()

    def test_interrupt_before_first_response_still_creates_checkpoint(self):
        args = self.recheck_args(1)
        client = Mock()
        client.post.side_effect = KeyboardInterrupt()
        self.assertEqual(self.run_main(recheck, args, client), 130)
        self.assertEqual(self.progress()["processed"], 0)

    def test_recheck_resume_retries_failed_items_before_unvisited(self):
        args = self.recheck_args(6)
        client = Mock()
        client.post.side_effect = RuntimeError("offline")
        self.assertEqual(self.run_main(recheck, args, client), 1)
        self.assertEqual(self.progress()["processed"], 5)
        resumed = Mock()
        resumed.post.return_value = response()
        self.assertEqual(self.run_main(recheck, args + ["--resume"], resumed), 0)
        self.assertEqual(resumed.post.call_count, 6)
        self.assertEqual(self.progress()["summary"], {"no_candidate": 6})

    def test_bulk_fuzzy_candidates_are_not_reported_as_exact_ids(self):
        args = self.bulk_args(1)
        client = Mock()
        client.post.return_value = response({"id": "v1", "title": "Something else"})
        self.assertEqual(self.run_main(bulk, args, client), 0)
        self.assertEqual(self.progress()["items"][0]["exact_ids"], [])
        markdown = (self.directory / "preview.md").read_text(encoding="utf-8")
        self.assertNotIn("精确标题匹配 ID：", markdown)

    def test_bulk_custom_exclusions_and_symlinks_are_not_queried(self):
        args = self.bulk_args(1)
        (self.root / "PrivateInbox").mkdir()
        (self.root / "Inbox").mkdir()
        (self.root / "Linked").symlink_to(self.root / "Test00", target_is_directory=True)
        client = Mock()
        client.post.return_value = response()
        self.assertEqual(self.run_main(bulk, args + ["--exclude-dir", "PrivateInbox"], client), 0)
        self.assertEqual(client.post.call_count, 1)
        self.assertEqual(self.progress()["inventory"]["directories_without_id"], 1)
        self.assertEqual(self.progress()["inventory"]["special_directories"], 2)

    def test_recheck_full_title_precedes_fallback_and_can_confirm_original(self):
        client = Mock()
        client.post.return_value = response({"id": "v2", "title": "Example 完全版"})
        result = recheck.review_queries(client, "Example 完全版", None)
        self.assertEqual(result["status"], "strict_exact_unique")
        self.assertEqual(client.post.call_count, 1)
        self.assertEqual(client.post.call_args.args[1]["filters"][2], "Example 完全版")
        self.assertEqual(result["strict_ids"], ["v2"])

    def test_stripped_edition_match_is_only_a_review_candidate(self):
        client = Mock()
        client.post.side_effect = [response(), response({"id": "v1", "title": "Example"})]
        result = recheck.review_queries(client, "Example 完全版", None)
        queries = [call.args[1]["filters"][2] for call in client.post.call_args_list]
        self.assertEqual(queries, ["Example 完全版", "Example"])
        self.assertEqual(result["status"], "fallback_candidate_review")
        self.assertEqual(result["strict_ids"], [])
        self.assertEqual(result["selected_vns"], [])
        self.assertEqual(result["candidate_vns"][0]["id"], "v1")
        self.assertEqual(len(result["query_attempts"]), 2)

    def test_incomplete_original_does_not_fall_back(self):
        client = Mock()
        client.post.return_value = response({"id": "v1", "title": "Example"}, more=True)
        result = recheck.review_queries(client, "Example FHD", None)
        self.assertFalse(result["complete"])
        self.assertEqual(client.post.call_count, 3)
        self.assertTrue(all(call.args[1]["filters"][2] == "Example FHD"
                            for call in client.post.call_args_list))

    def test_old_checkpoints_are_rejected_instead_of_reusing_unsafe_matches(self):
        args = self.bulk_args(1)
        (self.directory / "progress.json").write_text('{"complete": false}', encoding="utf-8")
        with self.assertRaises(SystemExit) as raised:
            self.run_main(bulk, args + ["--resume"], Mock())
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
