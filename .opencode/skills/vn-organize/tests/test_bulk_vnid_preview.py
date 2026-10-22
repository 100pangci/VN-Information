import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from bulk_vnid_preview import classify, exact_vn_matches, normalize, query_from_dirname  # noqa: E402
from recheck_vnid_candidates import choose_result, query_variants, strict_norm  # noqa: E402


class BulkPreviewTests(unittest.TestCase):
    def test_strip_developer_prefix_but_keep_source_name(self):
        self.assertEqual(query_from_dirname('[アリスソフト]妻みぐい3'),
                         ('妻みぐい3', '[アリスソフト]'))
        self.assertEqual(query_from_dirname('女王蜂的王房 玛瑙篇'),
                         ('女王蜂的王房 玛瑙篇', None))

    def test_normalize_width_case_and_preserve_punctuation(self):
        self.assertEqual(normalize('Canvas ～セピア色のモチーフ～'),
                         normalize('Canvas~セピア色のモチーフ~'))
        self.assertEqual(normalize('ＭＵＳＩＣＵＳ!'), normalize('musicus!'))
        self.assertNotEqual(normalize('MUSICUS!'), normalize('musicus'))

    def test_bulk_does_not_confirm_base_title_for_plus_edition(self):
        results = [{'id': 'v1', 'title': 'アマナツ'}]
        self.assertEqual(classify('アマナツ＋', None, results, False)[0], 'candidate_review')
        self.assertEqual(classify('アマナツ＋', None,
                                  [{'id': 'v2', 'title': 'アマナツ+'}], False)[0], 'exact_unique')

    def test_exact_match_requires_unique_complete_vn_id(self):
        results = [
            {'id': 'v1', 'title': 'Canvas', 'titles': [{'lang': 'ja', 'title': 'Canvas～セピア色～'}]},
            {'id': 'v2', 'title': 'Canvas 2', 'titles': [{'lang': 'ja', 'title': 'Canvas 2'}]},
        ]
        self.assertEqual([x['id'] for x in exact_vn_matches('Canvas ～セピア色～', results)], ['v1'])
        status, matches = classify('Canvas ～セピア色～', None, results[:1], False)
        self.assertEqual(status, 'exact_unique')
        self.assertEqual(matches[0]['id'], 'v1')
        status, _ = classify('Canvas ～セピア色～', None, results[:1], True)
        self.assertEqual(status, 'exact_but_incomplete')

    def test_same_exact_title_multiple_ids_is_ambiguous(self):
        results = [{'id': 'v1', 'title': 'Test'}, {'id': 'v2', 'title': 'Test'}]
        self.assertEqual(classify('Test', None, results, False)[0], 'ambiguous_exact')

    def test_fuzzy_search_suggestions_are_not_auto_match(self):
        results = [{'id': 'v1', 'title': 'A similar game'}]
        self.assertEqual(classify('game', None, results, False)[0], 'candidate_review')
        self.assertEqual(classify('nothing', None, [], False)[0], 'not_found')

    def test_manual_recheck_preserves_original_before_stripped_fallback(self):
        variants = query_variants('かりぐらし恋愛 FHD')
        self.assertEqual(variants[0], 'かりぐらし恋愛 FHD')
        self.assertIn('かりぐらし恋愛', variants)
        self.assertEqual(query_variants('アマカノ２＋')[-1], 'アマカノ２＋')
        self.assertNotEqual(strict_norm('アマカノ２'), strict_norm('アマカノ２＋'))

    def test_manual_recheck_preserves_semantic_plus_to_disambiguate(self):
        results = [
            {'id': 'v1', 'title': 'アマナツ', 'developers': [{'name': 'Azarashi Soft'}]},
            {'id': 'v2', 'title': 'アマナツ＋', 'developers': [{'name': 'Azarashi Soft'}]},
        ]
        status, chosen, strict, _ = choose_result('アマナツ', '[あざらしそふと]', results, True)
        self.assertEqual(status, 'strict_exact_unique')
        self.assertEqual([x['id'] for x in chosen], ['v1'])
        self.assertEqual([x['id'] for x in strict], ['v1'])

    def test_manual_recheck_does_not_drop_plus_even_in_loose_match(self):
        results = [{'id': 'v1', 'title': 'アマナツ', 'developers': [{'name': 'Studio'}]}]
        self.assertEqual(choose_result('アマナツ＋', '[Studio]', results, True)[0],
                         'search_candidates_only')

    def test_developer_narrowing_does_not_hide_incomplete_pages(self):
        results = [{'id': 'v1', 'title': 'Test', 'developers': [{'name': 'Studio'}]},
                   {'id': 'v2', 'title': 'Test', 'developers': [{'name': 'Other'}]}]
        self.assertEqual(choose_result('Test', '[Studio]', results, False)[0],
                         'strict_exact_but_incomplete')


if __name__ == '__main__':
    unittest.main()
