import copy
import unittest

from vision_benchmark.config import canonical_hash
from vision_benchmark.corpus_catalog import build_catalog
from vision_benchmark.screen_translations import screen_text_bundle, screen_text_markdown, translate_screen_text


def fixture():
    catalog=build_catalog()
    manifest={'cases':[e['case'] for e in catalog]}
    evidence={'frames':[],'assets':{},'collection_sha256':'a'*64,'unit_only':True}
    for entry in catalog:
        for stage in ('before','scene'):
            if stage not in entry:continue
            name=entry['case']['before_image'] if stage=='before' else entry['case']['image']
            controls=[]
            for widget in entry[stage]['controls']:
                x,y,w,h=widget['rect']
                controls.append({'id':widget['id'],'text':widget['text'],'class_name':widget['kind'],
                                 'visible':True,'enabled':widget['enabled'],'rect':[x,y,x+w,y+h]})
            evidence['frames'].append({'case_id':entry['case']['id'],'stage':stage,'image':name,'window':{'controls':controls}})
            evidence['assets'][name]={'file_sha256':canonical_hash(name)}
    # Match the measured annotation used in the controlled corpus.
    for case in manifest['cases']:
        if case['id'].startswith('l2-positive-') and int(case['id'].rsplit('-',1)[1])>=36:
            case['occluded_regions']=[[330,260,460,352]]
    return manifest,evidence


class ScreenTranslationTests(unittest.TestCase):
    def test_complete_controlled_corpus_preserves_source_and_binds_images(self):
        m,e=fixture();before=copy.deepcopy((m,e))
        bundle=screen_text_bundle(m,e)
        screens=[s for c in bundle['cases'] for s in c['screens'].values()]
        self.assertEqual(len(bundle['cases']),65)
        self.assertEqual(len(screens),71)
        self.assertEqual(sum(len(s['texts']) for s in screens),558)
        self.assertTrue(all(s['translation_complete'] for s in screens))
        self.assertEqual((m,e),before)
        self.assertTrue(all(s['image_sha256']==e['assets'][s['image']]['file_sha256'] for s in screens))
        self.assertFalse(bundle['images_changed'])
        self.assertEqual(screen_text_markdown(bundle).count('\n## '),65)

    def test_before_and_after_are_separate_and_no_causal_assumption_is_added(self):
        m,e=fixture();cases={c['case_id']:c for c in screen_text_bundle(m,e)['cases']}
        a=cases['l1-09']['screens']
        self.assertTrue(any('25%' in t['text_zh'] for t in a['before']['texts']))
        self.assertTrue(any('100%' in t['text_zh'] for t in a['scene']['texts']))
        self.assertEqual(translate_screen_text('3 pending tasks'),'有 3 项待处理任务。')
        self.assertEqual(translate_screen_text('1 pending task'),'有 1 项待处理任务。')

    def test_disabled_and_occluded_are_recorded_without_losing_text(self):
        m,e=fixture();cases={c['case_id']:c for c in screen_text_bundle(m,e)['cases']}
        disabled=next(t for t in cases['l2-negative-02']['screens']['scene']['texts'] if t['control_id']=='submit')
        self.assertFalse(disabled['enabled']);self.assertEqual(disabled['text_zh'],'提交')
        rows=cases['l2-positive-36']['screens']['scene']['texts']
        self.assertTrue(next(t for t in rows if t['control_id']=='target')['partially_occluded'])
        self.assertFalse(next(t for t in rows if t['control_id']=='cover')['partially_occluded'])

    def test_unknown_text_and_missing_evidence_are_not_guessed(self):
        self.assertIsNone(translate_screen_text('A new unseen warning.'))
        m,e=fixture();e['frames'].pop(0)
        screen=screen_text_bundle(m,e)['cases'][0]['screens']['scene']
        self.assertFalse(screen['translation_complete'])
        self.assertEqual(screen['texts'],[])
