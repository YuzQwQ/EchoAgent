"""Unit-only native-corpus contracts; drawn fixtures are never capture evidence.

No test in this module creates a window, loads a model, or dispatches input.
The 65-case collection below deliberately identifies itself as a unit fixture.
"""

import copy
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

from vision_benchmark.config import canonical_hash
from vision_benchmark.corpus import (annotate, apply_review, collect_native,
                                     load_collection, subtract_rect, write_review_html)
from vision_benchmark.corpus_catalog import build_catalog
from vision_benchmark.dataset import image_evidence, read_json, validate_regions, write_new_json


def observed_fixture(entry, *, offset=(3, 2)):
    """Pretend measured rectangles differ from layout requests, without Windows."""
    controls = []
    for widget in entry["scene"]["controls"]:
        left, top, width, height = widget["rect"]
        controls.append({"id": widget["id"], "class_name": {
            "button": "Button", "label": "Static", "edit": "Edit"
        }[widget["kind"]], "rect": [left + offset[0], top + offset[1],
                                    left + width + offset[0], top + height + offset[1]],
                         "visible": True, "enabled": widget["enabled"]})
    return {"controls": controls, "unit_fixture_only": True}


def write_fixture_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def make_collection_fixture(root):
    """Build an explicitly synthetic 65-case test input, not a native recording."""
    source = root / "unit-collection-fixture"
    (source / "images").mkdir(parents=True)
    cases, assets = [], {}
    for entry in build_catalog():
        value = annotate(entry, observed_fixture(entry))
        cases.append(value)
        for name in (value["image"], value["before_image"]):
            if name is None:
                continue
            index = len(assets) + 1
            image = Image.new("RGB", (900, 620), (index, 40, 65))
            ImageDraw.Draw(image).text((15, 15), "UNIT TEST FIXTURE - NOT CAPTURED", fill="white")
            image.save(source / name)
            assets[name] = image_evidence(source / name)
    manifest = {"schema_version": 1, "kind": "static_candidate",
                "name": "unit-fixture-only-not-native-evidence", "cases": cases}
    evidence = {"schema_version": 1, "kind": "native_control_collection",
                "status": "captured_pending_review", "source": "controlled_native_application",
                "test_fixture_only": True, "capture_backend": "unit-test-generated PNG; NOT a native capture",
                "manifest_sha256": canonical_hash(manifest), "assets": assets,
                "captured_case_count": 65, "window_closed": True,
                "model_calls": 0, "native_input_dispatches": 0, "formal_run_allowed": False}
    evidence["collection_sha256"] = canonical_hash(evidence)
    review = {"schema_version": 1, "kind": "native_collection_review",
              "collection_sha256": evidence["collection_sha256"], "reviewer": "unit-fixture-reviewer",
              "cases": [{"case_id": value["id"], "annotation_sha256": canonical_hash(value),
                         "image_sha256": assets[value["image"]]["file_sha256"],
                         "before_image_sha256": assets[value["before_image"]]["file_sha256"]
                         if value["before_image"] else None,
                         "approved": True, "notes": "Unit fixture judgment only; no real capture or human review."}
                        for value in cases]}
    review_path = root / "unit-review.json"
    write_new_json(source / "manifest.json", manifest)
    write_new_json(source / "collection.json", evidence)
    write_new_json(review_path, review)
    return {"source": source, "manifest": manifest, "evidence": evidence,
            "review": review, "review_path": review_path}


class NativeCorpusCatalogTests(unittest.TestCase):
    def test_catalog_counts_pairs_and_controlled_provenance(self):
        catalog = build_catalog()
        self.assertEqual(len(catalog), 65)
        self.assertEqual(Counter(entry["case"]["level"] for entry in catalog),
                         {"L1": 20, "L2_positive": 40, "L2_negative": 5})
        self.assertEqual(sum("before" in entry for entry in catalog), 6)
        self.assertEqual(sum(entry["case"]["before_image"] is not None for entry in catalog), 6)
        self.assertEqual(len({entry["case"]["id"] for entry in catalog}), 65)
        self.assertTrue(all(entry["case"]["source_group"].startswith("controlled-native-") for entry in catalog))
        groups = Counter(entry["case"]["source_group"] for entry in catalog)
        self.assertLess(len(groups), len(catalog))  # These are correlated scenario families.
        self.assertEqual(groups["controlled-native-status-error"], 8)
        self.assertEqual(groups["controlled-native-paired-state"], 6)
        self.assertEqual(groups["controlled-native-multi-panel"], 6)
        self.assertEqual({entry["case"]["category"] for entry in catalog if entry["case"]["level"] == "L2_negative"},
                         {"absent", "ambiguous"})

    def test_catalog_contains_only_pending_review_and_unique_control_ids(self):
        for entry in build_catalog():
            with self.subTest(case=entry["case"]["id"]):
                review = entry["case"]["review"]
                self.assertEqual(review["reviewer"], "")
                self.assertEqual(review["notes"], "")
                self.assertFalse(review["privacy_checked"])
                self.assertFalse(review["independent_from_debug"])
                self.assertFalse(review["visible_regions_checked"])
                for name in ("scene", "before"):
                    if name in entry:
                        ids = [control["id"] for control in entry[name]["controls"]]
                        self.assertEqual(len(ids), len(set(ids)))

    def test_annotations_use_observed_rectangles_without_mutating_catalog(self):
        entry = next(item for item in build_catalog() if item["case"]["id"] == "l2-positive-01")
        original = copy.deepcopy(entry)
        observed = observed_fixture(entry)
        target = next(item for item in observed["controls"] if item["id"] == "target")
        target["rect"] = [71, 193, 229, 237]
        annotated = annotate(entry, observed)
        self.assertEqual(annotated["valid_regions"], [[71, 193, 229, 237]])
        self.assertNotIn(entry["scene"]["controls"][2]["rect"], annotated["valid_regions"])
        self.assertEqual(entry, original)
        self.assertEqual(len(annotated["neighbor_regions"]), 4)

    def test_all_catalog_annotations_respect_visible_regions_and_negative_contract(self):
        for entry in build_catalog():
            with self.subTest(case=entry["case"]["id"]):
                annotated = annotate(entry, observed_fixture(entry))
                # Review is deliberately pending; only geometry is checked here.
                class Regions:
                    valid_regions = annotated["valid_regions"]
                    occluded_regions = annotated["occluded_regions"]
                    neighbor_regions = annotated["neighbor_regions"]
                validate_regions(Regions(), [900, 620])
                if annotated["level"] != "L2_positive":
                    self.assertEqual(annotated["valid_regions"], [])
                elif "multiple-valid" in annotated["source_group"]:
                    self.assertEqual(len(annotated["valid_regions"]), 2)
                elif "occluded" in annotated["source_group"]:
                    self.assertEqual(annotated["valid_regions"][0][2], annotated["occluded_regions"][0][0])

    def test_subtract_rect_preserves_exact_visible_pixel_set(self):
        target = [1, 2, 8, 9]
        covers = ([3, 4, 6, 7], [0, 0, 10, 10], [5, 0, 12, 12],
                  [8, 2, 10, 9], [0, 3, 4, 5], [2, 0, 4, 4])
        for cover in covers:
            with self.subTest(cover=cover):
                pieces = subtract_rect(target, cover)
                actual = [(x, y) for left, top, right, bottom in pieces
                          for x in range(left, right) for y in range(top, bottom)]
                expected = {(x, y) for x in range(target[0], target[2])
                            for y in range(target[1], target[3])
                            if not (cover[0] <= x < cover[2] and cover[1] <= y < cover[3])}
                self.assertEqual(set(actual), expected)
                self.assertEqual(len(actual), len(set(actual)))

    def test_multiple_occluders_do_not_restore_hidden_pixels(self):
        entry = next(item for item in build_catalog() if item["case"]["id"] == "l2-positive-36")
        observed = observed_fixture(entry)
        target = next(item for item in observed["controls"] if item["id"] == "target")
        target["rect"] = [20, 20, 80, 70]
        first = next(item for item in observed["controls"] if item["id"] == "cover")
        first["rect"] = [50, 10, 95, 80]
        observed["controls"].append({"id": "cover-2", "class_name": "Static",
                                     "rect": [10, 40, 60, 80], "visible": True, "enabled": True})
        entry["occluders"].append("cover-2")
        annotated = annotate(entry, observed)
        self.assertEqual(annotated["valid_regions"], [[20, 20, 50, 40]])

    def test_missing_hidden_disabled_and_nonbutton_targets_are_rejected(self):
        entry = next(item for item in build_catalog() if item["case"]["id"] == "l2-positive-01")
        for mutation in ("missing", "hidden", "disabled", "nonbutton", "duplicate"):
            with self.subTest(mutation=mutation):
                observed = observed_fixture(entry)
                target = next(item for item in observed["controls"] if item["id"] == "target")
                if mutation == "missing":
                    observed["controls"].remove(target)
                elif mutation == "hidden":
                    target["visible"] = False
                elif mutation == "disabled":
                    target["enabled"] = False
                elif mutation == "nonbutton":
                    target["class_name"] = "Static"
                else:
                    observed["controls"].append(target.copy())
                with self.assertRaises(ValueError):
                    annotate(entry, observed)

    def test_hidden_missing_or_fully_covering_occluder_rejected(self):
        entry = next(item for item in build_catalog() if item["case"]["id"] == "l2-positive-36")
        for mutation in ("missing", "hidden", "cover-all"):
            with self.subTest(mutation=mutation):
                observed = observed_fixture(entry)
                cover = next(item for item in observed["controls"] if item["id"] == "cover")
                if mutation == "missing":
                    observed["controls"].remove(cover)
                elif mutation == "hidden":
                    cover["visible"] = False
                else:
                    cover["rect"] = [0, 0, 900, 620]
                with self.assertRaises(ValueError):
                    annotate(entry, observed)

    def test_collection_without_explicit_flag_creates_no_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "not-created" / "collection"
            with self.assertRaisesRegex(ValueError, "explicit_native_capture_required"):
                collect_native(output, allow_native_capture=False)
            self.assertFalse(output.parent.exists())


class NativeCorpusReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.fixture = make_collection_fixture(self.root)

    def reject_review(self, review, expected="case_review_missing_or_stale"):
        write_fixture_json(self.fixture["review_path"], review)
        output = self.root / "must-not-be-published"
        with self.assertRaisesRegex(ValueError, expected):
            apply_review(self.fixture["source"], self.fixture["review_path"], output)
        self.assertFalse(output.exists())

    def test_unit_collection_has_71_hashed_images_and_is_explicitly_not_native_evidence(self):
        manifest, evidence = load_collection(self.fixture["source"])
        self.assertEqual(len(manifest["cases"]), 65)
        self.assertEqual(len(evidence["assets"]), 71)
        self.assertTrue(evidence["test_fixture_only"])
        self.assertIn("NOT a native capture", evidence["capture_backend"])
        self.assertFalse(evidence["formal_run_allowed"])

    def test_collection_and_review_hashes_must_match(self):
        review = copy.deepcopy(self.fixture["review"])
        review["collection_sha256"] = "0" * 64
        self.reject_review(review, "review_collection_mismatch")

    def test_reviews_bind_annotation_current_and_before_image_hashes(self):
        for field in ("annotation_sha256", "image_sha256", "before_image_sha256"):
            with self.subTest(field=field):
                review = copy.deepcopy(self.fixture["review"])
                item = next(value for value in review["cases"] if value["before_image_sha256"] is not None)
                item[field] = "0" * 64
                self.reject_review(review)

    def test_nonpaired_case_rejects_unexpected_before_hash(self):
        review = copy.deepcopy(self.fixture["review"])
        review["cases"][0]["before_image_sha256"] = "0" * 64
        self.reject_review(review)

    def test_unapproved_blank_notes_and_blank_reviewer_do_not_publish(self):
        for field, value, expected in (("approved", False, "case_review_missing_or_stale"),
                                        ("notes", "", "case_review_missing_or_stale"),
                                        ("notes", " \t\n", "case_review_missing_or_stale"),
                                        ("reviewer", "  ", "review_collection_mismatch")):
            with self.subTest(field=field, value=value):
                review = copy.deepcopy(self.fixture["review"])
                if field == "reviewer":
                    review[field] = value
                else:
                    review["cases"][0][field] = value
                self.reject_review(review, expected)

    def test_duplicate_or_unknown_review_case_cannot_replace_missing_review(self):
        for replacement in (self.fixture["review"]["cases"][1]["case_id"], "unknown-fixture-case"):
            with self.subTest(replacement=replacement):
                review = copy.deepcopy(self.fixture["review"])
                review["cases"][0]["case_id"] = replacement
                self.reject_review(review, "review_case_set_mismatch")

    def test_approval_requires_boolean_not_truthy_text(self):
        review = copy.deepcopy(self.fixture["review"])
        review["cases"][0]["approved"] = "true"
        self.reject_review(review, "approved")

    def test_annotation_tampering_invalidates_collection_before_review(self):
        manifest = copy.deepcopy(self.fixture["manifest"])
        manifest["cases"][0]["instruction"] = "Changed after review."
        write_fixture_json(self.fixture["source"] / "manifest.json", manifest)
        self.reject_review(self.fixture["review"], "collection_or_annotation_hash_mismatch")

    def test_image_tampering_invalidates_collection_before_review(self):
        value = self.fixture["manifest"]["cases"][0]
        Image.new("RGB", (900, 620), "white").save(self.fixture["source"] / value["image"])
        self.reject_review(self.fixture["review"], "collection_image_changed")

    def test_successful_review_is_unfrozen_and_does_not_grant_model_admission(self):
        output = self.root / "reviewed-unit-fixture"
        result = apply_review(self.fixture["source"], self.fixture["review_path"], output)
        self.assertEqual(result["status"], "reviewed_candidate")
        self.assertEqual(result["case_count"], 65)
        self.assertFalse(result["frozen"])
        self.assertFalse(result["formal_run_allowed"])
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(result["native_input_dispatches"], 0)
        manifest = read_json(output / "manifest.json")
        self.assertEqual(manifest["kind"], "static_candidate")
        self.assertNotIn("dataset_sha256", manifest)
        self.assertNotIn("development_exclusions", manifest)
        self.assertTrue(all(value["review"]["reviewer"] == "unit-fixture-reviewer" for value in manifest["cases"]))
        self.assertTrue(all(value["review"]["visible_regions_checked"] for value in manifest["cases"]))
        self.assertEqual(len(list((output / "images").glob("*.png"))), 71)
        proof = read_json(output / "review-evidence.json")
        self.assertFalse(proof["formal_run_allowed"])
        self.assertEqual(proof["collection_sha256"], self.fixture["evidence"]["collection_sha256"])
        self.assertEqual(proof["review_sha256"], canonical_hash(self.fixture["review"]))
        # Applying review publishes a new copy, leaving the source pending.
        self.assertEqual(read_json(self.fixture["source"] / "manifest.json"), self.fixture["manifest"])

    def test_review_output_cannot_overwrite_or_be_inside_source(self):
        for output in (self.root / "existing", self.fixture["source"] / "nested"):
            with self.subTest(output=output.name):
                if output.name == "existing":
                    output.mkdir()
                    (output / "sentinel.txt").write_text("preserve", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "new_external_reviewed_directory_required"):
                    apply_review(self.fixture["source"], self.fixture["review_path"], output)
                if output.name == "existing":
                    self.assertEqual((output / "sentinel.txt").read_text(encoding="utf-8"), "preserve")
                else:
                    self.assertFalse(output.exists())

    def test_html_escapes_annotations_sources_and_attribute_values(self):
        manifest = copy.deepcopy(self.fixture["manifest"])
        value = manifest["cases"][0]
        value["instruction"] = '<script>alert("instruction")</script>'
        value["source_group"] = "fixture <private> & source"
        value["rubric"]["state"] = ['<img src=x onerror="alert(1)">']
        value["id"] = 'fixture" onclick="alert(1)'
        value["image"] = 'images/a.png" onerror="alert(1)'
        write_review_html(self.fixture["source"], manifest, self.fixture["evidence"])
        document = (self.fixture["source"] / "review.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", document)
        self.assertNotIn('<img src=x onerror="alert(1)">', document)
        self.assertIn("&lt;script&gt;", document)
        self.assertIn("fixture &lt;private&gt; &amp; source", document)
        self.assertIn('id="fixture&quot; onclick=&quot;alert(1)"', document)
        self.assertIn('src="images/a.png&quot; onerror=&quot;alert(1)"', document)

    def test_html_is_new_output_only(self):
        path = self.fixture["source"] / "review.html"
        path.write_text("existing evidence", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            write_review_html(self.fixture["source"], self.fixture["manifest"], self.fixture["evidence"])
        self.assertEqual(path.read_text(encoding="utf-8"), "existing evidence")


if __name__ == "__main__":
    unittest.main()
