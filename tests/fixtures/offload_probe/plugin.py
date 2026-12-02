import json
import os
import sys
import asyncio
import subprocess

from rackticker import Module, Plugin, Provider, Snapshot, new_frame, offload


def parse(raw):
    return {"pid": os.getpid(), "value": json.loads(raw)}


class Feed(Provider):
    def __init__(self, context):
        pass

    async def fetch(self):
        task = asyncio.create_task(offload(parse, '{"ok": true}'))
        if sys.platform == 'win32':
            await asyncio.sleep(2)
            from app.core import offload as implementation
            workers = list(implementation._pool._processes.values())
            ids = [p.pid for p in workers]
            print('WORKERS', [(p.pid, p.is_alive(), p.exitcode) for p in workers], file=sys.stderr)
            command = 'Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -in @(' + ','.join(map(str,ids)) + ') } | Select-Object ProcessId,CommandLine | Format-List'
            result = await asyncio.to_thread(subprocess.run, ['powershell', '-NoProfile', '-Command', command], capture_output=True, text=True, timeout=3)
            print('WORKER COMMAND', result.stdout, result.stderr, file=sys.stderr)
        return Snapshot(await task)


class Screen(Module):
    name = 'offload_probe'

    def available(self, context):
        snapshot = context.snapshots.get(self.name)
        return bool(snapshot and snapshot.data)

    def render(self, context):
        snapshot = context.snapshots.get(self.name)
        isolated = bool(snapshot and snapshot.data and snapshot.data['pid'] != os.getpid()
                        and snapshot.data['value'] == {'ok': True})
        frame = new_frame()
        frame.paste((0, 255, 0) if isolated else (255, 0, 0), (0, 0, 128, 32))
        return frame


plugin = Plugin('offload_probe', 'Offload probe', module=Screen, provider=Feed)
