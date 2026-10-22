import json
import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
from render_name import choose_template, render_name  # noqa: E402


class RenderNameTests(unittest.TestCase):
    def setUp(self):
        self.data = {"developer": "ゆずソフト", "date": "20160729", "title": "千恋＊万花",
                     "vid": "v19073", "platform": "Windows", "group": "落樱汉化组",
                     "patch_date": "20171111", "language": "CHS"}

    def test_all_gui_fields(self):
        name = render_name(
            "[{developer}][{date}]{title}[{vid}][{platform}][{group}][{patch_date}][{language}]",
            self.data,
        )
        self.assertEqual(name,
                         "[ゆずソフト][20160729]千恋＊万花[v19073][Windows][落樱汉化组][20171111][CHS]")

    def test_custom_order_omitted_and_repeated_fields(self):
        self.assertEqual(render_name("【{group}】{title}[{vid}] - {vid}", self.data),
                         "【落樱汉化组】千恋＊万花[v19073] - v19073")

    def test_empty_patch_and_unknown(self):
        self.assertEqual(render_name("[{group}]{title}[{patch_date}]", {"title": "Test"}),
                         "[NO DATA]Test")
        self.assertEqual(render_name("{title}[{patch_date}]", {"title": "Test"},
                                     omit_empty_brackets=False), "Test[]")
        self.assertEqual(render_name("[{group}]{title}", {"title": "Test"}, unknown=""), "Test")

    def test_gui_fullwidth_mapping(self):
        self.assertEqual(render_name("{title}", {"title": ':?/\\*"<>|'}), "：？／＼＊”《》｜")

    def test_suffix_and_literal_braces(self):
        self.assertEqual(render_name("{{VN}}{title}", {"title": "Test"}, suffix=".part2.rar"),
                         "{VN}Test.part2.rar")

    def test_reject_unsupported_format_and_types(self):
        for template in ("{version}", "{title[0]}", "{title!r}", "{date:08}", "{title"):
            with self.subTest(template=template), self.assertRaises(ValueError):
                render_name(template, self.data)
        with self.assertRaises(ValueError):
            render_name("{date}", {"date": 20160729})

    def test_reject_unsafe_or_incompatible_names(self):
        for name in ("../Test", "a/b", "..", ".", "CON", "LPT1.txt", "x.", "x\nY"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                render_name(name, {})
        with self.assertRaises(ValueError):
            render_name("{title}", {"title": "长" * 100})
        with self.assertRaises(ValueError):
            render_name("{title}", {"title": "x/y"}, sanitize=False)
        with self.assertRaises(ValueError):
            render_name("Test", {}, suffix="/elsewhere")

    def test_can_disable_windows_sanitizing(self):
        self.assertEqual(render_name("{title}", {"title": "A:B?"}, sanitize=False), "A:B?")

    def test_preset_selection_and_override(self):
        config = json.loads((SKILL_ROOT / "naming.json").read_text(encoding="utf-8"))
        self.assertEqual(choose_template(config, "folder"), "[{developer}]{title}")
        self.assertEqual(choose_template(config, "folder", "带 VNDB ID"),
                         "[{developer}]{title}[{vid}]")
        self.assertEqual(choose_template(config, "folder", override="{title}"), "{title}")
        with self.assertRaises(ValueError):
            choose_template(config, "folder", "不存在")

    def test_presets_all_render(self):
        config = json.loads((SKILL_ROOT / "naming.json").read_text(encoding="utf-8"))
        for preset in config["templates"]:
            for kind in ("folder", "archive"):
                with self.subTest(preset=preset["name"], kind=kind):
                    self.assertTrue(render_name(choose_template(config, kind, preset["name"]),
                                                self.data))


if __name__ == "__main__":
    unittest.main()
