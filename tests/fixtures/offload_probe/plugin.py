import json
import faulthandler
import os

from rackticker import Module, Plugin, Provider, Snapshot, new_frame, offload


def parse(raw):
    return {"pid": os.getpid(), "value": json.loads(raw)}


class Feed(Provider):
    def __init__(self, context):
        pass

    async def fetch(self):
        faulthandler.dump_traceback_later(3)
        try:
            return Snapshot(await offload(parse, '{"ok": true}'))
        finally:
            faulthandler.cancel_dump_traceback_later()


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
