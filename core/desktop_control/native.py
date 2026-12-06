"""Small typed Win32 boundary. No process-wide DPI changes or legacy injection."""
from contextlib import contextmanager
import ctypes
import os

from core.desktop_control.models import ControlValidationError


@contextmanager
def physical_coordinates():
    if os.name != 'nt':
        raise ControlValidationError('dpi_context_unavailable', 'Physical coordinates require Windows')
    try:
        setter = ctypes.WinDLL('user32', use_last_error=True).SetThreadDpiAwarenessContext
        setter.argtypes = [ctypes.c_void_p]
        setter.restype = ctypes.c_void_p
        previous = setter(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except (AttributeError, OSError) as exc:
        raise ControlValidationError('dpi_context_unavailable', 'Per-monitor DPI context is unavailable') from exc
    if not previous:
        raise ControlValidationError('dpi_context_unavailable', 'Cannot establish physical coordinates')
    try:
        yield
    finally:
        if not setter(previous):
            raise ControlValidationError('dpi_context_restore_failed', 'Cannot restore thread DPI context')


class MouseInput(ctypes.Structure):
    _fields_ = [('dx', ctypes.c_int32), ('dy', ctypes.c_int32),
                ('mouseData', ctypes.c_uint32), ('dwFlags', ctypes.c_uint32),
                ('time', ctypes.c_uint32), ('dwExtraInfo', ctypes.c_size_t)]


class KeyboardInput(ctypes.Structure):
    _fields_ = [('wVk', ctypes.c_uint16), ('wScan', ctypes.c_uint16),
                ('dwFlags', ctypes.c_uint32), ('time', ctypes.c_uint32),
                ('dwExtraInfo', ctypes.c_size_t)]


class HardwareInput(ctypes.Structure):
    _fields_ = [('uMsg', ctypes.c_uint32), ('wParamL', ctypes.c_uint16), ('wParamH', ctypes.c_uint16)]


class InputUnion(ctypes.Union):
    _fields_ = [('mi', MouseInput), ('ki', KeyboardInput), ('hi', HardwareInput)]


class NativeInput(ctypes.Structure):
    _anonymous_ = ('payload',)
    _fields_ = [('type', ctypes.c_uint32), ('payload', InputUnion)]


def absolute_point(x, y, rect):
    left, top, width, height = rect
    if width <= 1 or height <= 1 or not (left <= x < left + width and top <= y < top + height):
        raise ControlValidationError('input_coordinate_outside_desktop', 'Point is outside physical desktop')
    return round((x - left) * 65535 / (width - 1)), round((y - top) * 65535 / (height - 1))


class WindowsSendInput:
    def __init__(self):
        if os.name != 'nt':
            raise ControlValidationError('input_backend_unavailable', 'SendInput requires Windows')
        self.user32 = ctypes.WinDLL('user32', use_last_error=True)
        self.user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(NativeInput), ctypes.c_int]
        self.user32.SendInput.restype = ctypes.c_uint
        self.user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        self.user32.GetSystemMetrics.restype = ctypes.c_int
        self.user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user32.GetAsyncKeyState.restype = ctypes.c_int16

    def virtual_rect(self):
        with physical_coordinates():
            return tuple(self.user32.GetSystemMetrics(index) for index in (76, 77, 78, 79))

    def key_down(self, vk):
        return bool(self.user32.GetAsyncKeyState(vk) & 0x8000)

    @staticmethod
    def mouse(flags, x=0, y=0, data=0):
        return NativeInput(type=0, mi=MouseInput(dx=x, dy=y, mouseData=data, dwFlags=flags))

    @staticmethod
    def key(vk, flags=0):
        return NativeInput(type=1, ki=KeyboardInput(wVk=vk, dwFlags=flags))

    def send(self, events):
        inputs = (NativeInput * len(events))(*events)
        with physical_coordinates():
            sent = self.user32.SendInput(len(events), inputs, ctypes.sizeof(NativeInput))
        if sent != len(events):
            raise ControlValidationError('input_partial_send', f'SendInput inserted {sent}/{len(events)} events')
