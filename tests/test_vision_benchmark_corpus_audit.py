"""Independent raster-mask checks with explicit unit-only native evidence."""
import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from vision_benchmark.config import canonical_hash
from vision_benchmark.corpus import annotate
from vision_benchmark.corpus_catalog import build_catalog
from vision_benchmark.corpus_audit import _mask, _same, audit_collection
from vision_benchmark.dataset import image_evidence


class CorpusAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'images').mkdir()
        catalog = build_catalog()
        self.manifest = {'cases': []}
        self.evidence = {'catalog_sha256': canonical_hash(catalog), 'collector_pid': os.getpid(),
                         'native_input_dispatches': 0, 'model_calls': 0, 'window_closed': True,
                         'collection_sha256': 'a' * 64, 'frames': [], 'assets': {}, 'unit_only': True}
        for index, entry in enumerate(catalog):
            for stage in ('before', 'scene'):
                if stage not in entry:
                    continue
                controls = []
                for item in entry[stage]['controls']:
                    x, y, w, h = item['rect']
                    controls.append({'id': item['id'], 'text': item['text'], 'rect': [x, y, x+w, y+h],
                                     'class_name': {'label':'Static','button':'Button','edit':'Edit'}[item['kind']],
                                     'enabled': item['enabled'], 'visible': True})
                window = {'pid': os.getpid(), 'title': 'Echo corpus capture UNIT TEST ONLY', 'dpi': 96,
                          'client_bounds': {'width':900,'height':620}, 'controls':controls}
                name = entry['case']['before_image'] if stage == 'before' else entry['case']['image']
                image = Image.new('RGB', (900,620), (index + 1, 30 if stage == 'scene' else 40, 60))
                ImageDraw.Draw(image).text((5,5),'UNIT TEST ONLY',fill='white')
                image.save(self.root / name)
                self.evidence['assets'][name] = image_evidence(self.root / name)
                self.evidence['frames'].append({'case_id':entry['case']['id'],'stage':stage,'image':name,
                    'started_monotonic_ns':1,'finished_monotonic_ns':2,'window':window})
                if stage == 'scene':
                    self.manifest['cases'].append(annotate(entry, window))

    def audit(self):
        with patch('vision_benchmark.corpus_audit.load_collection', return_value=(self.manifest,self.evidence)):
            return audit_collection(self.root)

    def test_occlusion_mask_is_canonical_binary(self):
        from PIL import ImageChops
        target = _mask([[0,0,10,10]],(20,20))
        cover = _mask([[5,0,10,10]],(20,20))
        visible = ImageChops.logical_and(target,ImageChops.invert(cover))
        self.assertTrue(_same(visible,_mask([[0,0,5,10]],(20,20))))

    def test_all_cases_pass_without_granting_review(self):
        result = self.audit()
        self.assertEqual(result['passed_cases'],65)
        self.assertEqual(result['status'],'automated_checks_passed')
        self.assertFalse(result['human_approval_granted'])
        self.assertFalse(result['formal_run_allowed'])
        self.assertEqual(result['model_calls'],0)

    def test_including_occluded_pixels_fails_independent_oracle(self):
        case = next(c for c in self.manifest['cases'] if c['id']=='l2-positive-36')
        case['valid_regions'] = [[150,280,390,326]]
        result = self.audit()
        failed = next(c for c in result['cases'] if c['case_id']==case['id'])
        self.assertIn('visible_target_exact_pixel_union',failed['failed_checks'])
        self.assertIn('no_target_occlusion_overlap',failed['failed_checks'])

    def test_catalog_text_and_stored_control_text_changes_are_detected(self):
        self.manifest['cases'][0]['instruction'] = 'Changed task'
        self.evidence['frames'][1]['window']['controls'][0]['text'] = 'Changed heading'
        result = self.audit()
        self.assertFalse(result['cases'][0]['checks']['instruction_and_rubric_match_catalog'])
        self.assertFalse(result['cases'][1]['checks']['scene_native_controls_match'])

    def test_missing_frame_or_invalid_region_is_reported(self):
        self.evidence['frames'].pop(0)
        self.manifest['cases'][-1]['neighbor_regions'] = [[-1,0,30,30]]
        result = self.audit()
        self.assertFalse(result['cases'][0]['passed'])
        self.assertFalse(result['cases'][-1]['passed'])


if __name__ == '__main__':
    unittest.main()
