"""Cooperative cancellation and a bounded bridge for synchronous Agent work."""
import asyncio
import concurrent.futures
import threading
from contextlib import contextmanager


class ExecutionCancelled(Exception):
    pass


_local = threading.local()
_init_lock = threading.Lock()


def check_cancelled():
    signal = getattr(_local, 'cancel_signal', None)
    if signal is not None and signal.is_set():
        raise ExecutionCancelled('Request was cancelled')


@contextmanager
def agent_execution(agent, cancel_signal):
    """Keep one request per Agent, including continuation and all generator steps."""
    with _init_lock:
        if not hasattr(agent, '_execution_lock'):
            agent._execution_lock = threading.RLock()
    previous = getattr(_local, 'cancel_signal', None)
    _local.cancel_signal = cancel_signal
    acquired = False
    try:
        while not acquired:
            check_cancelled()
            acquired = agent._execution_lock.acquire(timeout=.05)
        check_cancelled()
        yield
    finally:
        if acquired:
            agent._execution_lock.release()
        _local.cancel_signal = previous


async def stream_agent(agent, factory, cancel_signal):
    """Construct and consume the generator on a worker, with backpressure."""
    loop = asyncio.get_running_loop()
    output = asyncio.Queue(maxsize=32)
    stopped = threading.Event()

    class Signal:
        def is_set(self):
            return stopped.is_set() or cancel_signal.is_set()

    signal = Signal()

    def publish(kind, value=None):
        if signal.is_set():
            return
        future = asyncio.run_coroutine_threadsafe(output.put((kind, value)), loop)
        try:
            while True:
                if signal.is_set():
                    future.cancel()
                    return
                try:
                    future.result(timeout=.05)
                    return
                except concurrent.futures.TimeoutError:
                    continue
        except concurrent.futures.CancelledError:
            return

    def produce():
        try:
            with agent_execution(agent, signal):
                iterator = iter(factory())
                try:
                    while True:
                        check_cancelled()
                        try:
                            value = next(iterator)
                        except StopIteration:
                            break
                        check_cancelled()
                        publish('chunk', value)
                finally:
                    close = getattr(iterator, 'close', None)
                    if close:
                        close()
        except Exception as error:
            publish('error', error)
        finally:
            publish('done')

    worker = asyncio.create_task(asyncio.to_thread(produce))
    try:
        while True:
            if cancel_signal.is_set():
                raise ExecutionCancelled('Request was cancelled')
            try:
                kind, value = await asyncio.wait_for(output.get(), timeout=.1)
            except asyncio.TimeoutError:
                continue
            if kind == 'done':
                return
            if kind == 'error':
                raise value
            yield value
    finally:
        stopped.set()
        worker.cancel()


async def call_agent(agent, factory, cancel_signal):
    stream = stream_agent(agent, lambda: iter((factory(),)), cancel_signal)
    try:
        return await anext(stream)
    finally:
        await stream.aclose()
