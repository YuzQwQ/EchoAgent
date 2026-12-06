import json
import queue
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vision_benchmark.deployment import load_deployment
from vision_benchmark.protocols import protocol_evidence
from vision_benchmark.timing import measure_sequence, GpuSampler, OwnedWorker, WorkerExitedError


ROOT = Path(__file__).resolve().parents[1]
QWEN = ROOT / 'vision_benchmark/deployment.qwen.example.json'
KV = ROOT / 'vision_benchmark/deployment.kv.example.json'


class TimingTests(unittest.TestCase):
    def run_fake(self, deployments, mode='ok'):
        events = []

        class Sampler:
            samples = []

            def summary(self, start_index=0):
                return {'status': 'unavailable', 'sample_count': 0, 'observed_peak_used_mib': None}

            def close(self):
                events.append(('sampler_close', None))

        class Worker:
            def __init__(self, path, log):
                self.config = load_deployment(path)
                self.calls = 0
                events.append(('load', self.config.checkpoint))

            def receive(self, timeout):
                if mode == 'native_crash_load':
                    raise WorkerExitedError(-1073741819)
                if mode == 'interrupt_load':
                    raise KeyboardInterrupt()
                if mode == 'load_failed':
                    return {'event': 'load_failed', 'evidence': {'cuda_out_of_memory': True}}
                evidence = {'checkpoint': self.config.checkpoint, 'revision': self.config.revision,
                            'local_file_hashes_verified': True,
                            'configuration': self.config.model_dump(exclude={'model_directory'}),
                            'native_protocol': protocol_evidence(self.config.checkpoint)}
                if mode == 'identity_mismatch':
                    evidence['revision'] = '0' * 40
                return {'event': 'ready', 'input_sha256': 'same-input', 'evidence': evidence}

            def infer(self):
                self.calls += 1
                events.append(('infer', self.config.checkpoint))
                if mode == 'native_crash_infer':
                    raise WorkerExitedError(-1073741819)
                if mode == 'interrupt':
                    raise KeyboardInterrupt()
                if mode == 'timeout':
                    raise TimeoutError()
                return {'event': 'trial', 'status': 'ok' if mode != 'miss' else 'miss',
                        'input_sha256': 'wrong' if mode == 'input_mismatch' else 'same-input'}

            def close(self):
                events.append(('close', self.config.checkpoint))
                if mode == 'cleanup_failed':
                    raise OSError('private cleanup message')

        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'timing.json'
            if mode in ('interrupt', 'interrupt_load', 'cleanup_failed'):
                with self.assertRaises(OSError if mode == 'cleanup_failed' else KeyboardInterrupt):
                    measure_sequence(deployments, output, 3, Worker, Sampler)
                report = json.loads(output.read_text())
            else:
                report = measure_sequence(deployments, output, 3, Worker, Sampler)
                self.assertEqual(json.loads(output.read_text()), report)
        return report, events

    def test_first_warm_input_and_serial_switch_order(self):
        report, events = self.run_fake([QWEN, KV, QWEN])
        self.assertEqual(report['status'], 'measured')
        self.assertEqual(len(report['runs']), 3)
        self.assertEqual(report['native_input_dispatches'], 0)
        self.assertFalse(report['formal_quality_evaluated'])
        for run in report['runs']:
            self.assertEqual([t['phase'] for t in run['trials']], ['first', 'warm', 'warm', 'warm'])
            self.assertEqual({t['input_sha256'] for t in run['trials']}, {'same-input'})
            self.assertEqual(run['warm']['successes'], 3)
            self.assertIsNone(run['warm']['formal_p95'])
        for index, event in enumerate(events):
            if event[0] == 'load' and index > 0:
                self.assertEqual(events[index - 1][0], 'close')
        self.assertEqual(events[-2][0], 'close')
        self.assertEqual(events[-1][0], 'sampler_close')
        self.assertIsNotNone(report['runs'][1]['switched_from'])

    def test_timeout_stops_requests_and_retains_planned_denominator(self):
        report, events = self.run_fake([QWEN], 'timeout')
        run = report['runs'][0]
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(len(run['trials']), 1)
        self.assertEqual(run['trials'][0]['status'], 'timeout')
        self.assertEqual(run['warm']['planned_trials'], 3)
        self.assertEqual(run['warm']['failures_or_not_run'], 3)
        self.assertEqual(events[-2][0], 'close')

    def test_misses_are_not_successful_latency_samples(self):
        report, _ = self.run_fake([QWEN], 'miss')
        run = report['runs'][0]
        self.assertEqual(run['warm']['attempted_trials'], 3)
        self.assertEqual(run['warm']['successes'], 0)
        self.assertEqual(run['warm']['failures_or_not_run'], 3)
        self.assertIsNone(run['warm']['median_success_ms'])

    def test_load_failure_has_no_image_trial(self):
        report, events = self.run_fake([KV], 'load_failed')
        run = report['runs'][0]
        self.assertEqual(run['status'], 'load_failed')
        self.assertEqual(run['trials'], [])
        self.assertTrue(run['load_failure']['evidence']['cuda_out_of_memory'])
        self.assertFalse(any(event[0] == 'infer' for event in events))

    def test_load_failure_retains_all_unattempted_trials_and_duration(self):
        report, _ = self.run_fake([KV], 'load_failed')
        run = report['runs'][0]
        self.assertEqual(run['planned_trials'], 4)
        self.assertEqual(run['trials_without_result'], 4)
        self.assertEqual(run['warm']['planned_trials'], 3)
        self.assertEqual(run['warm']['attempted_trials'], 0)
        self.assertEqual(run['warm']['failures_or_not_run'], 3)
        self.assertIsNone(run['warm']['median_success_ms'])
        self.assertGreaterEqual(run['run_observed_seconds'], 0)

    def test_identity_and_input_mismatch_fail_closed(self):
        for mode in ('identity_mismatch', 'input_mismatch'):
            with self.subTest(mode=mode):
                report, events = self.run_fake([QWEN], mode)
                self.assertEqual(report['status'], 'failed')
                self.assertEqual(events[-2][0], 'close')

    def test_interruption_is_not_marked_complete_and_closes_worker(self):
        report, events = self.run_fake([QWEN, KV], 'interrupt')
        self.assertEqual(report['status'], 'interrupted')
        self.assertEqual(len(report['runs']), 1)
        self.assertEqual(report['runs'][0]['status'], 'interrupted')
        self.assertEqual(report['runs'][0]['trials'][0]['status'], 'interrupted')
        self.assertEqual(report['runs'][0]['trials_without_result'], 3)
        self.assertEqual(events[-2][0], 'close')

    def test_existing_report_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'existing.json'
            output.write_text('prior evidence')
            with self.assertRaisesRegex(ValueError, 'timing_report_exists'):
                measure_sequence([QWEN], output)
            self.assertEqual(output.read_text(), 'prior evidence')

    def test_interrupt_during_load_is_not_a_model_load_failure(self):
        report, events = self.run_fake([QWEN], 'interrupt_load')
        run = report['runs'][0]
        self.assertEqual(report['status'], 'interrupted')
        self.assertEqual(run['status'], 'interrupted')
        self.assertNotIn('load_failure', run)
        self.assertEqual(run['trials'], [])
        self.assertEqual(run['trials_without_result'], 4)
        self.assertEqual(run['warm']['failures_or_not_run'], 3)
        self.assertEqual(events[-2][0], 'close')

    def test_cleanup_failure_still_closes_sampler_and_cannot_report_success(self):
        report, events = self.run_fake([QWEN], 'cleanup_failed')
        self.assertEqual(report['status'], 'cleanup_failed')
        self.assertEqual(events[-1][0], 'sampler_close')
        self.assertEqual(report['cleanup_error_type'], 'OSError')
        self.assertNotIn('private cleanup message', json.dumps(report))

    def test_missing_gpu_sampler_is_unavailable_not_zero_memory(self):
        with patch('vision_benchmark.timing.subprocess.Popen', side_effect=FileNotFoundError):
            sampler = GpuSampler()
        self.assertEqual(sampler.summary()['status'], 'unavailable')
        self.assertIsNone(sampler.summary()['observed_peak_used_mib'])
        sampler.close()

    def test_sampler_peak_is_observed_usage_with_explicit_sample_count(self):
        with patch('vision_benchmark.timing.subprocess.Popen', side_effect=FileNotFoundError):
            sampler = GpuSampler()
        sampler.samples = [[0.1, 3000], [0.2, 9000], [0.3, 4000]]
        self.assertEqual(sampler.summary()['observed_peak_used_mib'], 9000)
        self.assertEqual(sampler.summary(2)['observed_peak_used_mib'], 4000)
        self.assertEqual(sampler.summary()['sample_count'], 3)

    def test_native_worker_exit_retains_windows_exit_code(self):
        worker = OwnedWorker.__new__(OwnedWorker)
        worker.lines = queue.Queue()
        worker.lines.put({'event': 'worker_exited'})

        class Process:
            def poll(self):
                return 3221225477  # Windows access violation, not a CUDA OOM.

        worker.process = Process()
        with self.assertRaises(ValueError) as caught:
            worker.receive(1)
        self.assertEqual(caught.exception.exit_details,
                         {'returncode': 3221225477, 'exit_code_hex': '0xC0000005'})

    def test_native_crash_is_retained_in_load_and_inference_reports(self):
        for mode in ('native_crash_load', 'native_crash_infer'):
            with self.subTest(mode=mode):
                report, events = self.run_fake([KV], mode)
                run = report['runs'][0]
                self.assertEqual(report['status'], 'failed')
                location = run if mode == 'native_crash_load' else run['trials'][0]
                self.assertEqual(location['worker_exit'],
                                 {'returncode': -1073741819, 'exit_code_hex': '0xC0000005'})
                self.assertEqual(run['warm']['failures_or_not_run'], 3)
                self.assertEqual(events[-2][0], 'close')


if __name__ == '__main__':
    unittest.main()
