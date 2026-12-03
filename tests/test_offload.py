import asyncio
import importlib.util
import os
import operator
from pathlib import Path
import sys
import tempfile
import time
import unittest

from app.core import offload


class HelperRecyclingTests(unittest.TestCase):
    """The helper process is replaced every so often, and no parse waits for it."""

    def setUp(self):
        self.saved = offload.TASKS_PER_HELPER
        offload.TASKS_PER_HELPER = 3
        offload.enable()

    def tearDown(self):
        offload.shutdown()
        offload.TASKS_PER_HELPER = self.saved
        offload._enabled = False

    def test_a_warm_helper_takes_over_and_work_never_stalls(self):
        async def go():
            pools, slowest = set(), 0.0
            for n in range(40):
                start = time.monotonic()
                self.assertEqual(await asyncio.wait_for(offload.offload(operator.add, n, 1), 20), n + 1)
                pools.add(id(offload._pool))
                if n > 0:   # the first call starts the first helper
                    slowest = max(slowest, time.monotonic() - start)
                await asyncio.sleep(.05)
            return pools, slowest
        pools, slowest = asyncio.run(go())
        self.assertGreater(len(pools), 1)       # it was replaced
        self.assertLess(slowest, 1.0)           # and nothing waited for a new one to start

    def test_file_loaded_plugin_parses_in_another_process_even_after_recycling(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'plugin.py'
            path.write_text('import json, os\ndef parse(raw):\n    return os.getpid(), json.loads(raw)\n')
            name = 'rackticker_installed_offload_test'
            spec = importlib.util.spec_from_file_location(name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            try:
                async def go():
                    workers = set()
                    for _ in range(14):
                        pid, data = await asyncio.wait_for(offload.offload(module.parse, '{"ok": true}'), 20)
                        self.assertNotEqual(pid, os.getpid(), 'plugin work fell back to a thread')
                        self.assertEqual(data, {'ok': True})
                        workers.add(pid)
                        await asyncio.sleep(.1)
                    self.assertGreater(len(workers), 1)
                asyncio.run(go())
            finally:
                sys.modules.pop(name, None)
                offload._plugin_files.discard((name, str(path.resolve())))


if __name__ == "__main__":
    unittest.main()


class HelperMemoryLogTest(unittest.TestCase):
    def test_a_job_that_balloons_the_helper_is_named_even_when_it_fails(self):
        import io
        from contextlib import redirect_stderr
        from pathlib import Path
        from unittest import mock
        from app.core import offload
        with tempfile.TemporaryDirectory() as folder:
            entry = Path(folder, 'markets', 'plugin.py')
            entry.parent.mkdir()
            entry.write_text('def parse(raw):\n    raise ValueError(raw)\n')
            sizes = iter([50.0, 180.0, 60.0])
            err = io.StringIO()
            with mock.patch.object(offload, '_resident_mb', lambda: next(sizes)), redirect_stderr(err):
                with self.assertRaises(ValueError):
                    offload._call_plugin('rackticker_installed_markets_test', str(entry), 'parse', ('x',))
            self.assertIn('markets.parse (failed', err.getvalue())
            self.assertIn('50 -> 180 MB', err.getvalue())
