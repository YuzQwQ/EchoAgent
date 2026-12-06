import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_vision_benchmark_corpus import make_collection_fixture
from vision_benchmark.config import canonical_hash
from vision_benchmark.dataset import write_new_json
from vision_benchmark.review_workbench import build_workbench


class WorkbenchBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixture=make_collection_fixture(Path(self.temp.name))
        self.root=self.fixture['source']
        self.review=copy.deepcopy(self.fixture['review'])
        self.review['reviewer']=''
        for row in self.review['cases']:
            row.update(approved=False,notes='')
        write_new_json(self.root/'review-template.json',self.review)

    def test_new_page_preserves_source_decisions_and_cannot_overwrite(self):
        before=(self.root/'review-template.json').read_bytes()
        output=self.root/'review-workbench.html'
        result=build_workbench(self.root,output)
        self.assertFalse(result['human_approval_granted'])
        self.assertEqual((self.root/'review-template.json').read_bytes(),before)
        with self.assertRaises(ValueError):
            build_workbench(self.root,output)

    def test_bad_binding_or_extra_contract_fields_do_not_create_page(self):
        for mode in ('binding','extra'):
            review=copy.deepcopy(self.review)
            if mode=='binding':review['cases'][0]['image_sha256']='f'*64
            else:review['cases'][0]['unexpected']='x'
            (self.root/'review-template.json').unlink()
            write_new_json(self.root/'review-template.json',review)
            output=self.root/'review-workbench.html'
            with self.assertRaises(ValueError):build_workbench(self.root,output)
            self.assertFalse(output.exists())

    def test_embedded_content_cannot_close_script_tag(self):
        manifest=copy.deepcopy(self.fixture['manifest'])
        manifest['cases'][0]['instruction']='</script><script>alert(1)</script>'
        self.review['cases'][0]['annotation_sha256']=canonical_hash(manifest['cases'][0])
        (self.root/'review-template.json').unlink()
        write_new_json(self.root/'review-template.json',self.review)
        output=self.root/'review-workbench.html'
        with patch('vision_benchmark.review_workbench.load_collection',return_value=(manifest,self.fixture['evidence'])):
            build_workbench(self.root,output)
        document=output.read_text(encoding='utf-8')
        self.assertNotIn('</script><script>alert(1)',document)
        self.assertIn('\\u003c/script\\u003e',document)
