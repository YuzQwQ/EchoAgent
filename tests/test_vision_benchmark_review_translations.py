import copy
import unittest

from vision_benchmark.config import canonical_hash
from vision_benchmark.corpus_catalog import build_catalog
from vision_benchmark.review_translations import translate_case, translation_bundle, translation_markdown


class ReviewTranslationTests(unittest.TestCase):
    def test_all65_tasks_and_all_rubric_alternatives_are_translated_without_source_changes(self):
        cases=[entry['case'] for entry in build_catalog()]
        before=copy.deepcopy(cases)
        bundle=translation_bundle({'cases':cases},'a'*64)
        self.assertEqual(len(bundle['cases']),65)
        self.assertTrue(all(c['translation_complete'] for c in bundle['cases']))
        self.assertEqual(sum(bool(c['rubric_zh']) for c in bundle['cases']),20)
        for source, translated in zip(cases,bundle['cases']):
            self.assertEqual(translated['translation_source_sha256'],canonical_hash({'instruction':source['instruction'],'rubric':source['rubric']}))
            self.assertEqual(set(translated['rubric_zh']),set(source['rubric']))
            for key in source['rubric']:
                self.assertEqual(len(translated['rubric_zh'][key]),len(source['rubric'][key]))
        self.assertEqual(cases,before)
        self.assertFalse(bundle['scoring_inputs_changed'])
        document=translation_markdown(bundle)
        self.assertEqual(document.count('\n## '),65)

    def test_changed_source_does_not_reuse_stale_translation(self):
        case=copy.deepcopy(build_catalog()[0]['case'])
        case['instruction']='A newly changed task.'
        self.assertIsNone(translate_case(case)['instruction_zh'])
        self.assertFalse(translate_case(case)['translation_complete'])
        case=copy.deepcopy(build_catalog()[0]['case'])
        case['rubric']['state']=['A newly changed state.']
        self.assertFalse(translate_case(case)['translation_complete'])

    def test_direction_negative_and_noncausal_change_qualifiers_are_preserved(self):
        entries={e['case']['id']:translate_case(e['case']) for e in build_catalog()}
        self.assertIn('北部果园',entries['l2-positive-11']['instruction_zh'])
        self.assertIn('左侧可见',entries['l2-positive-36']['instruction_zh'])
        self.assertIn('启用状态',entries['l2-negative-02']['instruction_zh'])
        self.assertIn('任意一个',entries['l2-positive-31']['instruction_zh'])
        self.assertEqual(entries['l1-13']['rubric_zh']['changes'],['待处理任务数量从 3 项减少到 1 项。'])
        self.assertEqual(len(entries['l1-15']['rubric_zh']['next_step']),2)
