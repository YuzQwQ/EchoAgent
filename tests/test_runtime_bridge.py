import asyncio
import threading
import types
import unittest

from core.runtime import stream_agent, ExecutionCancelled


class RuntimeBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_consumer_bounds_production_and_closes_generator(self):
        produced, closed = [], threading.Event()
        def chunks():
            try:
                for index in range(10_000):
                    produced.append(index)
                    yield index
            finally:
                closed.set()
        stream = stream_agent(types.SimpleNamespace(), chunks, threading.Event())
        self.assertEqual(0, await anext(stream))
        await asyncio.sleep(.1)
        self.assertLessEqual(len(produced), 34)
        await stream.aclose()
        self.assertTrue(await asyncio.to_thread(closed.wait, 1))

    async def test_cancellation_while_waiting_for_agent_never_calls_factory(self):
        agent = types.SimpleNamespace()
        entered, release = threading.Event(), threading.Event()
        def first():
            entered.set()
            release.wait(3)
            yield 'first'
        active = stream_agent(agent, first, threading.Event())
        first_result = asyncio.create_task(anext(active))
        self.assertTrue(await asyncio.to_thread(entered.wait, 1))
        cancelled = threading.Event()
        called = []
        waiting = stream_agent(agent, lambda: called.append(1) or iter(('second',)), cancelled)
        second_result = asyncio.create_task(anext(waiting))
        try:
            await asyncio.sleep(.05)
            cancelled.set()
            with self.assertRaises(ExecutionCancelled):
                await asyncio.wait_for(second_result, .5)
            self.assertEqual([], called)
        finally:
            release.set()
            await first_result
            await active.aclose()
            await waiting.aclose()


if __name__ == '__main__':
    unittest.main()
