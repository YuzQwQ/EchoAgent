"""Opt-in current-code Win32 regression; one disposable own window, one left click."""
import io
import os
import sys
import time
import unittest

from PIL import Image


@unittest.skipUnless(os.name == 'nt' and os.getenv('ECHO_VISION_DESKTOP_TEST') == '1',
                     'Explicit isolated own-window native integration')
class OwnWindowIntegrationTests(unittest.TestCase):
    def test_real_click_lease_frame_replay_and_cancel(self):
        from vision_benchmark.desktop import model_cases
        from vision_benchmark.desktop_window import OwnedTestWindow, monitor_inventory
        from vision_benchmark.desktop_control import OwnWindowController, SETTINGS
        from core.desktop_control.input import WindowsDesktopInputAdapter
        from core.desktop_control.windows import VisibleWindowResolver, WindowFrameCapture
        from core.desktop_control.models import ControlValidationError

        self.assertNotIn('config',sys.modules)
        self.assertNotIn('dotenv',sys.modules)
        window = OwnedTestWindow()
        controller = None
        try:
            resolver = VisibleWindowResolver()
            adapter = WindowsDesktopInputAdapter(resolver=resolver,settings=SETTINGS)
            controller = OwnWindowController(window,resolver,WindowFrameCapture(),adapter)
            monitor = monitor_inventory()[0]
            cases = model_cases()
            window.present(cases[0]['image'],monitor)
            frame = controller.freeze()
            image = Image.open(io.BytesIO(frame.png)).convert('RGB')
            self.assertEqual(image.tobytes(),cases[0]['image'].tobytes())
            result = controller.execute(frame,[.5,.5])
            self.assertTrue(result.ok,result.model_dump())
            deadline = time.monotonic()+2
            while len(window.messages)<2 and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertEqual([m['message'] for m in window.messages],['down','up'])
            self.assertTrue(all(max(abs(a-b) for a,b in zip(m['point'],[320,240]))<=1 for m in window.messages))
            with self.assertRaises(ControlValidationError): controller.execute(frame,[.5,.5])
            window.present(cases[1]['image'],monitor)
            with self.assertRaises(ControlValidationError) as stale: controller.execute(frame,[.5,.5])
            self.assertEqual(stale.exception.error_type,'frame_changed')
            fresh = controller.freeze()
            controller.token.cancel()
            with self.assertRaises(ControlValidationError): controller.execute(fresh,[.5,.5])
            self.assertEqual(len(window.messages),2)
            self.assertNotIn('config',sys.modules)
            self.assertNotIn('dotenv',sys.modules)
        finally:
            try:
                if controller: controller.close()
            finally:
                window.close()
        self.assertTrue(window.closed.is_set())


if __name__ == '__main__': unittest.main()
