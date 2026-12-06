import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from core.desktop_control.models import ClientBounds, WindowIdentity, DesktopInputResult, ControlValidationError
from vision_benchmark.desktop import coverage, model_cases, run_desktop, interpret_model_result
from vision_benchmark.deployment import load_deployment
from vision_benchmark.desktop_control import OwnWindowController


ROOT = Path(__file__).resolve().parents[1]


class OwnWindowTests(unittest.TestCase):
    def fixture(self):
        target = WindowIdentity(hwnd=12, process_id=os.getpid(), title='Echo vision acceptance test',
            client_bounds=ClientBounds(left=100, top=50, width=640, height=480),
            foreground=True, minimized=False, visible=True, dpi=144, dpi_scale=1.5)
        window = SimpleNamespace(hwnd=12, title=target.title, cancelled=threading.Event())
        current = [target]
        image = [b'own-generated-test-frame']
        calls = []

        class Resolver:
            backend = SimpleNamespace(snapshot=lambda hwnd: current[0])

            def revalidate(self, frozen, **kwargs):
                if not current[0].foreground:
                    raise ControlValidationError('target_not_foreground', 'focus changed')
                if current[0] != frozen:
                    raise ControlValidationError('target_bounds_changed', 'geometry changed')
                return current[0]

        class Adapter:
            def execute(self, burst, bound_target, **kwargs):
                calls.append(burst)
                return DesktopInputResult(ok=True, owner_id=kwargs['owner_id'], target_ref=bound_target.identity_ref,
                    actions_attempted=1, actions_completed=1, elapsed_ms=1, message='fake test only')

            def release_all(self):
                pass

        now = [100.0]
        capture = SimpleNamespace(capture_png=lambda *args: image[0])
        controller = OwnWindowController(window, Resolver(), capture, Adapter(), clock=lambda: now[0])
        return controller, window, target, current, image, calls, now

    def test_one_frame_one_click_lease_and_replay_denied(self):
        c, _, target, _, _, calls, _ = self.fixture()
        frame = c.freeze()
        self.assertEqual(frame.sha256, hashlib.sha256(frame.png).hexdigest())
        self.assertTrue(c.execute(frame, [.5, .5]).ok)
        self.assertEqual('left', calls[0].actions[0].button)
        with self.assertRaises(ControlValidationError):
            c.execute(frame, [.5, .5])
        self.assertEqual(len(calls), 1)
        c.close()

    def test_frame_focus_geometry_expiry_cancel_and_foreign_pid_block_before_adapter(self):
        for mode in ('frame', 'focus', 'geometry', 'expiry', 'cancel', 'foreign_pid'):
            with self.subTest(mode=mode):
                c, window, target, current, image, calls, now = self.fixture()
                frame = c.freeze()
                if mode == 'frame': image[0] = b'changed frame'
                elif mode == 'focus': current[0] = target.model_copy(update={'foreground': False})
                elif mode == 'geometry': current[0] = target.model_copy(update={'client_bounds': ClientBounds(left=200,top=50,width=640,height=480)})
                elif mode == 'expiry': now[0] += 31
                elif mode == 'cancel': window.cancelled.set()
                else: window.hwnd = 99
                with self.assertRaises(ControlValidationError): c.execute(frame, [.5, .5])
                self.assertEqual([], calls)
                c.close()

    def test_foreign_window_never_receives_a_lease(self):
        c, window, target, current, *_ = self.fixture()
        current[0] = target.model_copy(update={'process_id': os.getpid() + 1})
        with self.assertRaises(ControlValidationError): c.freeze()

    def test_single_monitor_and_same_dpi_do_not_satisfy_coverage(self):
        first = {'monitor_rect':[0,0,2560,1440], 'dpi':144}
        self.assertEqual(coverage([first])['cross_monitor'], 'unavailable')
        self.assertEqual(coverage([first])['mixed_dpi'], 'unavailable')
        second = {'monitor_rect':[-1920,0,0,1080], 'dpi':144}
        self.assertEqual(coverage([first,second])['cross_monitor'], 'tested')
        self.assertEqual(coverage([first,second])['mixed_dpi'], 'unavailable')
        second['dpi'] = 96
        self.assertEqual(coverage([first,second])['mixed_dpi'], 'tested')
        self.assertEqual(coverage([first,second])['negative_origin'], 'tested')

    def test_debug_images_are_ten_generated_cases_with_valid_regions(self):
        cases = model_cases()
        self.assertEqual(len(cases), 10)
        for case in cases:
            x0,y0,x1,y1 = case['region']
            self.assertTrue(0 <= x0 < x1 <= 640 and 0 <= y0 < y1 <= 480)
            self.assertEqual(case['image'].getpixel(((x0+x1)//2,(y0+y1)//2)), (0,204,102))

    def test_user_focus_change_stops_before_reposition_or_reactivation(self):
        from vision_benchmark.desktop_window import OwnedTestWindow
        window = OwnedTestWindow.__new__(OwnedTestWindow)
        window.hwnd = 12
        window.image = Image.new('RGB',(640,480),'white')
        window.cancelled = threading.Event()
        window.invoke = lambda function: function()
        gui = mock.Mock()
        gui.GetForegroundWindow.return_value = 99
        with mock.patch.dict(sys.modules, {'win32gui':gui,'win32con':mock.Mock()}):
            with self.assertRaises(ControlValidationError):
                window.present(window.image, {'work_rect':[0,0,1920,1080]})
        self.assertTrue(window.cancelled.is_set())
        gui.SetWindowPos.assert_not_called()
        gui.SetForegroundWindow.assert_not_called()

    def test_missing_authorization_rejects_before_creating_output(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'new-output'
            with self.assertRaisesRegex(ValueError, 'authorization_required'):
                run_desktop(ROOT / 'vision_benchmark/deployment.uitars-nf4.example.json', output)
            self.assertFalse(output.exists())

    def test_invalid_model_suggestion_retains_response_without_dispatchable_point(self):
        config = load_deployment(ROOT / 'vision_benchmark/deployment.uitars-nf4.example.json')
        text = "Thought: synthetic test\nAction: click(start_box='(900,20)')"
        result = {'text':text,'metrics':{'processed_image_size':[644,476]},'input_tokens':684,'output_tokens':22}
        evidence = interpret_model_result(config,result,(640,480))
        self.assertEqual(evidence['status'],'blocked')
        self.assertEqual(evidence['error_code'],'out_of_range')
        self.assertEqual(evidence['model_response'],text)
        self.assertEqual(evidence['output_tokens'],22)
        self.assertNotIn('grounding',evidence)

    def test_isolated_desktop_import_and_lease_do_not_import_business_config(self):
        script = '''
import sys,importlib.abc
class Block(importlib.abc.MetaPathFinder):
 def find_spec(self, fullname, *args):
  if fullname in {'config','dotenv','core.tools.base'}: raise AssertionError('business dependency imported')
sys.meta_path.insert(0,Block())
from vision_benchmark.desktop_control import SETTINGS
from core.desktop_control.leases import ControlLeaseScope,ControlLeaseStore,new_lease_request
from core.desktop_control.models import WindowIdentity,ClientBounds,ActionBurst,InputAction
t=WindowIdentity(hwnd=1,process_id=1,title='isolated',client_bounds=ClientBounds(left=0,top=0,width=100,height=100),visible=True,minimized=False,foreground=True,dpi=96,dpi_scale=1.)
s=ControlLeaseScope.build(owner_id='test',target=t,allowed_actions=['click'],allowed_buttons=['left'],duration_seconds=10,max_actions=1,max_cycles=1,cadence_ms=500,settings=SETTINGS)
store=ControlLeaseStore(settings=SETTINGS)
l=store.grant(new_lease_request(scope=s,objective='own test',settings=SETTINGS))
assert store.authorize(l.lease_id,owner_id='test',target=t,runtime_mode='chat',burst=ActionBurst(actions=(InputAction(type='click',x=.5,y=.5,button='left',clicks=1),)),consume=True).allowed
assert 'config' not in sys.modules and 'dotenv' not in sys.modules
'''
        result = subprocess.run([sys.executable,'-c',script],cwd=ROOT,capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__ == '__main__': unittest.main()
