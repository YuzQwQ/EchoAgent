import unittest

from core.observer import (
    ObservationRequest,
    ObserverChangeDetector,
    ObserverPipeline,
    ObserverState,
)


class FakeVision:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def analyze_image(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.response


class FakeChangeDetector:
    def __init__(self, should_trigger):
        self.should_trigger_value = should_trigger
        self.calls = []

    def should_trigger(self, image_bytes, now_ts):
        self.calls.append((image_bytes, now_ts))
        return self.should_trigger_value


class ObserverPipelineTests(unittest.TestCase):
    def test_parses_observer_json_with_markdown_fence(self):
        vision = FakeVision('```json\n{"description":"VSCode is open","category":"NOTICE"}\n```')
        pipeline = ObserverPipeline(vision_service=vision)

        result, decision = pipeline.observe(
            ObservationRequest(image_bytes=b"demo", source_type="screen"),
            observer_state=ObserverState(),
            apply_change_filter=False,
        )

        self.assertTrue(result.ok)
        self.assertEqual("VSCode is open", result.description)
        self.assertEqual("NOTICE", result.category)
        self.assertEqual("record", decision.action)

    def test_invalid_observer_json_returns_structured_error(self):
        vision = FakeVision("not json")
        pipeline = ObserverPipeline(vision_service=vision)

        result, decision = pipeline.observe(
            ObservationRequest(image_bytes=b"demo"),
            observer_state=ObserverState(),
            apply_change_filter=False,
        )

        self.assertFalse(result.ok)
        self.assertEqual("invalid_json", result.error_type)
        self.assertEqual("error", decision.action)

    def test_speak_category_uses_budget_and_records_speak(self):
        vision = FakeVision('{"description":"A risky event happened","category":"SPEAK"}')
        state = ObserverState()
        pipeline = ObserverPipeline(vision_service=vision)

        result, decision = pipeline.observe(
            ObservationRequest(image_bytes=b"demo"),
            observer_state=state,
            now_ts=100.0,
            apply_change_filter=False,
        )

        self.assertTrue(result.ok)
        self.assertEqual("speak", decision.action)
        self.assertEqual([100.0], state.speak_history)

    def test_change_detector_skip_does_not_call_vision(self):
        vision = FakeVision('{"description":"should not be used","category":"SPEAK"}')
        detector = FakeChangeDetector(False)
        pipeline = ObserverPipeline(vision_service=vision, change_detector=detector)

        result, decision = pipeline.observe(
            ObservationRequest(image_bytes=b"demo"),
            observer_state=ObserverState(),
            now_ts=100.0,
            apply_change_filter=True,
        )

        self.assertTrue(result.skipped)
        self.assertEqual("skip", decision.action)
        self.assertEqual([], vision.calls)
        self.assertEqual(1, len(detector.calls))


if __name__ == "__main__":
    unittest.main()
