"""Evaluator fixtures are synthetic tool tests, never the 65-image candidate set."""

import contextlib
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, PngImagePlugin

from vision_benchmark.__main__ import main
from vision_benchmark.config import canonical_hash
from vision_benchmark.dataset import (freeze_dataset, image_evidence, load_dataset, make_template,
                                      read_json, write_new_json)
from vision_benchmark.evaluation import (adapter_evidence, build_static_messages, evaluate, make_plan,
                                         response_hash)
from vision_benchmark.protocols import KV, QWEN, UITARS


def prepare_fixture(root: Path) -> dict:
    source, development, frozen = root / "source", root / "development", root / "frozen"
    source.mkdir(parents=True)
    development.mkdir()
    Image.new("RGB", (100, 80), "black").save(development / "debug.png")
    review = {"reviewer": "fixture-author", "privacy_checked": True, "independent_from_debug": True,
              "visible_regions_checked": True, "notes": "Synthetic evaluator test only; not benchmark evidence."}
    cases = []
    definitions = [("state", "L1", "state_error"), ("paired", "L1", "paired_change"),
                   ("complex", "L1", "complex_window")]
    definitions += [(name, "L2_positive", "grounding") for name in
                    ("hit", "multi", "neighbor", "miss", "range", "format", "timeout", "service", "missing", "load")]
    definitions += [("negative-absent", "L2_negative", "absent"), ("negative-ambiguous", "L2_negative", "ambiguous")]
    for index, (name, level, category) in enumerate(definitions):
        Image.new("RGB", (100, 80), (index + 1, 30, 40)).save(source / (name + ".png"))
        paired = category == "paired_change"
        if paired:
            Image.new("RGB", (100, 80), (201, 30, 40)).save(source / (name + "-before.png"))
        keys = ["state", "error", "next_step"] + (["changes"] if paired else [])
        cases.append({"id": name, "level": level, "category": category, "instruction": "Describe this screen." if level == "L1" else "Click Save.",
                      "source_group": "fixture-" + name, "image": name + ".png",
                      "before_image": name + "-before.png" if paired else None,
                      "valid_regions": ([[10, 10, 20, 20], [30, 30, 40, 40]] if name == "multi" else [[10, 10, 20, 20]]) if level == "L2_positive" else [],
                      "occluded_regions": [[10, 20, 20, 30]] if level == "L2_positive" else [],
                      "neighbor_regions": [[20, 10, 30, 20]] if level == "L2_positive" else [],
                      "rubric": {key: ["Acceptable " + key, "Another acceptable " + key] for key in keys} if level == "L1" else {},
                      "review": review.copy()})
    draft = {"schema_version": 1, "kind": "static_tooling_fixture", "name": "tool-tests-only", "cases": cases}
    write_new_json(source / "manifest.json", draft)
    freeze_dataset(source, frozen, [development])
    return {"source": source, "development": development, "frozen": frozen, "draft": draft}


def prepare_log(root: Path, dataset: Path, checkpoint=QWEN, track="product_contract") -> dict:
    deployment = {"checkpoint": checkpoint, "revision": "a" * 40, "model_directory": "unused-not-loaded",
                  "served_model": "tool-test"}
    deployment_file = root / "deployment.json"
    write_new_json(deployment_file, deployment)
    plan = make_plan(dataset, deployment_file, track)
    plan_file = root / "plan.json"
    write_new_json(plan_file, plan)
    answer = json.dumps({"state": "Ready", "error": "None", "next_step": "Save", "changes": None})
    paired = json.dumps({"state": "Ready", "error": "None", "next_step": "Save", "changes": "Button enabled"})
    values = {"state": ("ok", answer), "paired": ("ok", paired),
              "hit": ("ok", '{"action":"click","point":[15,15]}'),
              "multi": ("ok", '{"action":"click","point":[35,35]}'),
              "neighbor": ("ok", '{"action":"click","point":[25,15]}'),
              "miss": ("ok", '{"action":"click","point":[70,70]}'),
              "range": ("ok", '{"action":"click","point":[100,80]}'),
              "format": ("ok", 'arbitrary text'), "timeout": ("timeout", ""),
              "service": ("service_error", ""), "load": ("deployment_failed", ""),
              "negative-absent": ("ok", '{"action":"abstain"}'),
              "negative-ambiguous": ("ok", '{"action":"abstain"}')}
    responses = [{"case_id": key, "status": status, "text": text, "elapsed_ms": float(index + 1)}
                 for index, (key, (status, text)) in enumerate(values.items())
                 if checkpoint == QWEN or key not in {"state", "paired"}]
    log = {"schema_version": 1, "kind": "static_response_log", "dataset_sha256": plan["dataset_sha256"],
           "plan_sha256": plan["plan_sha256"], "deployment": plan["deployment"], "track": track,
           "adapter_sha256": plan["adapter"]["sha256"], "backend_versions": {"fixture": "not-a-model"},
           "weight_manifest_sha256": "b" * 64, "responses": responses}
    response_file = root / "responses.json"
    write_new_json(response_file, log)
    reviews = {"schema_version": 1, "dataset_sha256": plan["dataset_sha256"], "reviews": [
        {"case_id": key, "response_sha256": response_hash(values[key][1]), "reviewer": "independent-evaluator",
         "independent": True, "criteria": dict({"state": True, "error": True, "next_step": True},
                                               **({"changes": False} if key == "paired" else {})),
         "notes": "Bound semantic test judgment."} for key in ("state", "paired") if checkpoint == QWEN]}
    review_file = root / "reviews.json"
    write_new_json(review_file, reviews)
    return {"plan": plan, "plan_file": plan_file, "log": log, "response_file": response_file,
            "reviews": reviews, "review_file": review_file}


class StaticDatasetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = prepare_fixture(self.root)

    def write_draft(self, value):
        (self.data["source"] / "manifest.json").write_text(json.dumps(value), encoding="utf-8")

    def assert_rejected(self, draft):
        self.write_draft(draft)
        destination = self.root / "rejected"
        with self.assertRaises(ValueError):
            freeze_dataset(self.data["source"], destination, [self.data["development"]])
        self.assertFalse(destination.exists())

    def test_template_has_65_empty_slots_no_images_and_cannot_freeze(self):
        output = self.root / "candidate"
        result = make_template(output)
        self.assertEqual(result["case_slots"], 65)
        self.assertFalse(list(output.rglob("*.png")))
        manifest = read_json(output / "manifest.json")
        self.assertEqual([sum(case["level"] == name for case in manifest["cases"])
                          for name in ("L1", "L2_positive", "L2_negative")], [20, 40, 5])
        with self.assertRaises(ValueError):
            freeze_dataset(output, self.root / "candidate-frozen", [self.data["development"]])

    def test_snapshot_is_self_contained_hash_bound_and_not_admission(self):
        manifest = load_dataset(self.data["frozen"])
        self.assertEqual(len(manifest["cases"]), 15)
        self.assertFalse(manifest["admission_granted"])
        self.assertEqual(manifest["kind"], "static_tooling_fixture_frozen")
        # Source changes do not change the already copied snapshot.
        Image.new("RGB", (100, 80), "orange").save(self.data["source"] / "state.png")
        self.assertEqual(load_dataset(self.data["frozen"]), manifest)

    def test_freeze_rejects_unreviewed_occluded_neighbor_and_bad_rectangles(self):
        mutations = [("review", {**self.data["draft"]["cases"][3]["review"], "privacy_checked": False}),
                     ("valid_regions", [[10, 10, 21, 21]]), ("valid_regions", [[-1, 0, 10, 10]]),
                     ("valid_regions", [[0, 0, 101, 80]]), ("valid_regions", [[10, 10, 10, 20]]),
                     ("valid_regions", [[True, 0, 10, 10]])]
        for key, value in mutations:
            with self.subTest(key=key, value=value):
                draft = copy.deepcopy(self.data["draft"])
                draft["cases"][3][key] = value
                self.assert_rejected(draft)

    def test_rejects_duplicate_case_wrong_count_unpaired_and_missing_rubric(self):
        for mode in ("duplicate", "candidate_count", "before", "rubric", "negative", "whitespace"):
            with self.subTest(mode=mode):
                draft = copy.deepcopy(self.data["draft"])
                if mode == "duplicate":
                    draft["cases"][1]["id"] = draft["cases"][0]["id"]
                elif mode == "candidate_count":
                    draft["kind"] = "static_candidate"
                elif mode == "before":
                    draft["cases"][1]["before_image"] = None
                elif mode == "rubric":
                    draft["cases"][1]["rubric"].pop("changes")
                elif mode == "negative":
                    draft["cases"][-1]["valid_regions"] = [[1, 1, 2, 2]]
                else:
                    draft["cases"][0]["instruction"] = "  "
                self.assert_rejected(draft)

    def test_rejects_external_asset_paths(self):
        for name in ("../debug.png", "C:/secret.png", "/tmp/a.png", "folder\\a.png", "./state.png", "state.jpg"):
            with self.subTest(name=name):
                draft = copy.deepcopy(self.data["draft"])
                draft["cases"][0]["image"] = name
                self.assert_rejected(draft)

    def test_excludes_identical_pixels_even_if_png_reencoded(self):
        original = self.data["development"] / "debug.png"
        changed = self.data["source"] / "state.png"
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("different", "encoding")
        with Image.open(original) as image:
            image.save(changed, pnginfo=metadata, compress_level=0)
        self.assertNotEqual(image_evidence(original)["file_sha256"], image_evidence(changed)["file_sha256"])
        self.assertEqual(image_evidence(original)["pixel_sha256"], image_evidence(changed)["pixel_sha256"])
        self.assert_rejected(self.data["draft"])

    def test_exclusion_inventory_is_required_and_output_not_overwritten(self):
        for roots in ([], [self.root / "absent"]):
            with self.subTest(roots=roots), self.assertRaises(ValueError):
                freeze_dataset(self.data["source"], self.root / "new", roots)
        with self.assertRaises(ValueError):
            freeze_dataset(self.data["source"], self.data["frozen"], [self.data["development"]])

    def test_review_flags_require_actual_boolean_true(self):
        for flag in (1, "true", False):
            with self.subTest(flag=flag):
                draft = copy.deepcopy(self.data["draft"])
                draft["cases"][0]["review"]["privacy_checked"] = flag
                self.assert_rejected(draft)

    def test_frozen_image_and_manifest_tampering_rejected(self):
        manifest_file = self.data["frozen"] / "manifest.json"
        original = manifest_file.read_text(encoding="utf-8")
        manifest = json.loads(original)
        manifest["cases"][0]["instruction"] = "Altered instruction"
        manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "dataset_hash"):
            load_dataset(self.data["frozen"])
        manifest_file.write_text(original, encoding="utf-8")
        asset = self.data["frozen"] / manifest["cases"][0]["image"]
        Image.new("RGB", (100, 80), "pink").save(asset)
        with self.assertRaisesRegex(ValueError, "asset_hash"):
            load_dataset(self.data["frozen"])

    def test_duplicate_json_keys_and_nonfinite_rejected(self):
        path = self.root / "bad.json"
        for text in ('{"a":1,"a":2}', '{"x":NaN}', '{"x":Infinity}'):
            path.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                read_json(path)

    def test_full_size_schema_accepts_complete_annotations_and_rejects_duplicate_images(self):
        # Generated images exercise the schema only; nothing from this test is
        # delivered as a real frozen benchmark or model-quality evidence.
        source = self.root / "schema-65"
        make_template(source)
        draft = read_json(source / "manifest.json")
        for index, case in enumerate(draft["cases"]):
            case["instruction"] = "Test instruction"
            case["source_group"] = "schema-test-" + str(index)
            case["review"] = self.data["draft"]["cases"][0]["review"].copy()
            case["rubric"] = {key: ["Test rubric"] for key in case["rubric"]}
            if case["level"] == "L2_positive":
                case["valid_regions"] = [[1, 1, 4, 4]]
            Image.new("RGB", (10, 10), (index + 1, 90, 100)).save(source / case["image"])
            if case["before_image"]:
                Image.new("RGB", (10, 10), (index + 1, 91, 100)).save(source / case["before_image"])
        path = source / "manifest.json"
        path.write_text(json.dumps(draft), encoding="utf-8")
        result = freeze_dataset(source, self.root / "schema-65-frozen", [self.data["development"]])
        self.assertEqual(result["case_count"], 65)
        self.assertFalse(result["admission_granted"])
        with Image.open(source / draft["cases"][0]["image"]) as image:
            image.save(source / draft["cases"][1]["image"])
        with self.assertRaisesRegex(ValueError, "distinct_current_images"):
            freeze_dataset(source, self.root / "schema-65-rejected", [self.data["development"]])


class StaticEvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = prepare_fixture(self.root)
        self.logs = prepare_log(self.root, self.data["frozen"])

    def score(self, reviews=True):
        return evaluate(self.data["frozen"], self.logs["response_file"], self.logs["plan_file"],
                        self.logs["review_file"] if reviews else None)

    def write_log(self):
        self.logs["response_file"].write_text(json.dumps(self.logs["log"]), encoding="utf-8")

    def test_all_failures_stay_in_denominators_and_tracks_are_explicit(self):
        result = self.score()
        self.assertEqual(result["l2_positive"]["hit_at_1"], {"numerator": 2, "denominator": 10, "value": .2})
        self.assertEqual(result["l2_negative"]["correct_abstention"]["value"], 1)
        self.assertEqual(result["outcomes"]["missing_response"], 2)
        for key in ("timeout", "service_error", "deployment_failed", "neighbor_misclick", "format_failure", "out_of_range", "miss"):
            self.assertEqual(result["outcomes"][key], 1)
        self.assertEqual(result["l2_positive"]["center_error_sample_count"], 4)
        self.assertEqual(result["track"], "product_contract")
        self.assertEqual(result["status"], "preparation_only")
        self.assertFalse(result["model_quality_evaluated"])
        self.assertFalse(result["formal_run_allowed"])
        self.assertEqual(result["model_calls"], result["native_input_dispatches"], 0)

    def test_l1_format_and_semantics_are_separate_changes_only_paired(self):
        result = self.score()
        self.assertEqual(result["l1"]["all_criteria_correct"]["numerator"], 1)
        self.assertEqual(result["l1"]["all_criteria_correct"]["denominator"], 3)
        self.assertEqual(result["l1"]["criteria"]["changes"], {"numerator": 0, "denominator": 1, "value": 0, "reviewed": 1})
        self.assertEqual(result["l1"]["criteria"]["next_step"]["numerator"], 2)
        no_reviews = self.score(reviews=False)
        self.assertEqual(no_reviews["l1"]["all_criteria_correct"]["numerator"], 0)
        self.assertEqual(no_reviews["outcomes"]["unreviewed"], 2)
        self.assertTrue(next(item for item in no_reviews["cases"] if item["case_id"] == "state")["format_valid"])

    def test_semantic_review_bound_to_exact_answer_case_dataset_and_criteria(self):
        for mutation in ("answer", "dataset", "criteria", "duplicate", "nonl1"):
            with self.subTest(mutation=mutation):
                reviews = copy.deepcopy(self.logs["reviews"])
                if mutation == "answer":
                    reviews["reviews"][0]["response_sha256"] = "c" * 64
                elif mutation == "dataset":
                    reviews["dataset_sha256"] = "d" * 64
                elif mutation == "criteria":
                    reviews["reviews"][0]["criteria"].pop("error")
                elif mutation == "duplicate":
                    reviews["reviews"].append(reviews["reviews"][0])
                else:
                    reviews["reviews"][0]["case_id"] = "hit"
                self.logs["review_file"].write_text(json.dumps(reviews), encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.score()

    def test_latency_counts_success_and_failure_without_hiding_timeouts(self):
        result = self.score()
        self.assertEqual(result["latency"]["completed_responses"]["sample_count"], 10)
        self.assertEqual(result["latency"]["failed_requests"]["sample_count"], 3)
        self.assertEqual(result["latency"]["missing_timing_count"], 2)
        self.assertEqual(result["latency"]["completed_responses"]["p95_ms"], 13)

    def test_empty_log_is_not_perfect_score_or_zero_millisecond_latency(self):
        self.logs["log"]["responses"] = []
        self.write_log()
        result = self.score(reviews=False)
        self.assertEqual(result["outcomes"], {"missing_response": 15})
        self.assertEqual(result["l2_positive"]["hit_at_1"]["denominator"], 10)
        self.assertIsNone(result["latency"]["completed_responses"]["p95_ms"])

    def test_rejects_duplicate_unknown_case_and_tampered_protocol(self):
        original = copy.deepcopy(self.logs["log"])
        for mode in ("duplicate", "unknown", "adapter", "plan", "dataset", "track"):
            with self.subTest(mode=mode):
                self.logs["log"] = copy.deepcopy(original)
                value = self.logs["log"]
                if mode == "duplicate":
                    value["responses"].append(value["responses"][0])
                elif mode == "unknown":
                    value["responses"][0]["case_id"] = "unknown"
                elif mode in {"adapter", "plan", "dataset"}:
                    value[mode + "_sha256"] = "f" * 64
                else:
                    value["track"] = "raw_model"
                self.write_log()
                with self.assertRaises(ValueError):
                    self.score()

    def test_product_format_rejects_nonfinite_bool_duplicate_keys_and_multiple_actions(self):
        for text in ('{"action":"click","point":[true,15]}', '{"action":"click","point":[NaN,15]}',
                     '{"action":"click","point":[19.6,19.6]}',
                     '{"action":"abstain","action":"click","point":[15,15]}',
                     '[{"action":"click","point":[15,15]}]', '{"action":"type","text":"x"}'):
            with self.subTest(text=text):
                next(item for item in self.logs["log"]["responses"] if item["case_id"] == "hit")["text"] = text
                self.write_log()
                result = self.score()
                self.assertEqual(next(item for item in result["cases"] if item["case_id"] == "hit")["status"], "format_failure")

    def test_visible_edge_uses_half_open_regions_and_occluded_part_is_miss(self):
        for point, status in (([10, 10], "hit"), ([19, 19], "hit"), ([20, 10], "neighbor_misclick"), ([15, 20], "miss")):
            next(item for item in self.logs["log"]["responses"] if item["case_id"] == "hit")["text"] = json.dumps({"action": "click", "point": point})
            self.write_log()
            result = self.score()
            self.assertEqual(next(item for item in result["cases"] if item["case_id"] == "hit")["status"], status)

    def test_wrong_negative_click_and_positive_abstention_are_separate(self):
        for item in self.logs["log"]["responses"]:
            if item["case_id"] == "negative-absent":
                item["text"] = '{"action":"click","point":[15,15]}'
            if item["case_id"] == "hit":
                item["text"] = '{"action":"abstain"}'
        self.write_log()
        result = self.score()
        self.assertEqual(result["l2_positive"]["hit_at_1"]["numerator"], 1)
        self.assertEqual(result["l2_negative"]["correct_abstention"]["value"], .5)
        self.assertEqual(result["l2_negative"]["false_positive"]["value"], .5)

    def test_valid_semantics_cannot_override_product_format_failure(self):
        item = next(item for item in self.logs["log"]["responses"] if item["case_id"] == "state")
        item["text"] = "Ready with no error; save next."
        self.write_log()
        self.logs["reviews"]["reviews"][0]["response_sha256"] = response_hash(item["text"])
        self.logs["review_file"].write_text(json.dumps(self.logs["reviews"]), encoding="utf-8")
        result = self.score()
        state = next(item for item in result["cases"] if item["case_id"] == "state")
        self.assertEqual(state["status"], "format_failure")
        self.assertTrue(all(state["semantic_review"]["criteria"].values()))
        self.assertFalse(state["correct"])

    def test_rehashed_plan_cannot_replace_requested_instruction(self):
        plan = copy.deepcopy(self.logs["plan"])
        plan["requests"][0]["instruction"] = "Changed to leak answer"
        plan["plan_sha256"] = canonical_hash({key: value for key, value in plan.items() if key != "plan_sha256"})
        self.logs["log"]["plan_sha256"] = plan["plan_sha256"]
        self.write_log()
        self.logs["plan_file"].write_text(json.dumps(plan), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "request_plan_changed"):
            self.score()

    def test_uitars_missing_processor_evidence_is_failure_with_full_denominator(self):
        directory = self.root / "uitars-missing-evidence"
        directory.mkdir()
        logs = prepare_log(directory, self.data["frozen"], UITARS, "raw_model")
        hit = next(item for item in logs["log"]["responses"] if item["case_id"] == "hit")
        hit["text"] = "Action: click(start_box='(15,15)')"
        logs["response_file"].write_text(json.dumps(logs["log"]), encoding="utf-8")
        result = evaluate(self.data["frozen"], logs["response_file"], logs["plan_file"])
        self.assertEqual(next(item for item in result["cases"] if item["case_id"] == "hit")["status"], "missing_processor_evidence")
        self.assertEqual(result["l2_positive"]["hit_at_1"]["denominator"], 10)

    def test_request_plan_has_no_ground_truth_and_preserves_pair_order(self):
        requests = self.logs["plan"]["requests"]
        self.assertFalse(any("rubric" in item or "valid_regions" in item for item in requests))
        case = next(case for case in load_dataset(self.data["frozen"])["cases"] if case["id"] == "paired")
        from vision_benchmark.dataset import Case
        before, after = object(), object()
        messages = build_static_messages(QWEN, Case.model_validate(case), "raw_model", {case["before_image"]: before, case["image"]: after})
        self.assertIs(messages[0]["content"][0]["image"], before)
        self.assertIs(messages[0]["content"][1]["image"], after)
        self.assertNotIn('Return only a JSON', messages[0]["content"][-1]["text"])

    def test_native_adapters_and_missing_l1_capability_are_not_merged(self):
        for checkpoint in (QWEN, KV, UITARS):
            directory = self.root / checkpoint.split("/")[0]
            directory.mkdir()
            logs = prepare_log(directory, self.data["frozen"], checkpoint, "raw_model")
            for item in logs["log"]["responses"]:
                if item["case_id"] == "hit":
                    if checkpoint == QWEN:
                        item["text"] = '[{"point_2d":[150,187.5]}]'
                    elif checkpoint == KV:
                        item["text"] = '<tool_call>{"name":"computer_use","arguments":{"action":"left_click","coordinate":[150,187.5]}}</tool_call>'
                    else:
                        item["text"] = "Thought: Save.\nAction: click(start_box='(30,30)')"
                        item["processed_image_size"] = [200, 160]
            logs["response_file"].write_text(json.dumps(logs["log"]), encoding="utf-8")
            result = evaluate(self.data["frozen"], logs["response_file"], logs["plan_file"])
            self.assertEqual(next(item for item in result["cases"] if item["case_id"] == "hit")["status"], "hit")
            self.assertEqual(result["not_applicable_count"], 0 if checkpoint == QWEN else 3)
            self.assertEqual(result["l2_positive"]["hit_at_1"]["denominator"], 10)
            if checkpoint != QWEN:
                self.assertIsNone(result["l1"]["all_criteria_correct"]["value"])
                self.assertFalse(result["l2_negative"]["abstention_protocol_supported"])

    def test_cli_writes_report_once_and_imports_no_business_or_model_runtime(self):
        report = self.root / "audit.json"
        arguments = ["static-evaluate", "--dataset", str(self.data["frozen"]), "--responses", str(self.logs["response_file"]),
                     "--plan", str(self.logs["plan_file"]), "--output", str(report)]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(arguments), 0)
            self.assertEqual(main(arguments), 2)
        self.assertEqual(read_json(report)["status"], "preparation_only")
        script = """
import importlib.abc, sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'config', 'dotenv', 'torch', 'transformers', 'core', 'win32gui'}:
            raise AssertionError('forbidden_import:' + fullname)
sys.meta_path.insert(0, Guard())
from vision_benchmark.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
        arguments[-1] = str(self.root / "isolated-audit.json")
        result = subprocess.run([sys.executable, "-c", script, *arguments], cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
