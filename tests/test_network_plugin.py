import asyncio
from datetime import datetime
import importlib.util
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("network_test", ROOT / "plugins" / "network" / "rackticker_network.py")
net = importlib.util.module_from_spec(spec)
spec.loader.exec_module(net)

NOW = 1796470000.0


def context(data, t=1.5):
    return SimpleNamespace(now=datetime.fromtimestamp(NOW).astimezone(), animation_time=t, scene=1,
                           config={"display": {"fps": 30}, "plugins": {"network": dict(net.plugin.defaults)}},
                           snapshots={"network": SimpleNamespace(data=data)})


def snapshot(**changes):
    samples = [(NOW - (60 - i) * 10, None if i in (40, 41) else 12.0 + i % 5) for i in range(60)]
    loss, jitter = net.summarize(samples, NOW)
    data = {"ms": 14.0, "online": True, "since": NOW - 90000, "loss": loss, "jitter": jitter,
            "spark": net.spark(samples, NOW), "router": {"address": "192.168.1.1", "ms": 1.5},
            "dns": {"server": "192.168.1.1", "ms": 9.0},
            "services": [{"name": "NAS", "ms": 1.0}, {"name": "Plex", "ms": None}],
            "drops_today": 1, "last_outage": [NOW - 7200, NOW - 7150], "checked": True}
    data.update(changes)
    return data


class ParsingTests(unittest.TestCase):
    def test_services(self):
        self.assertEqual(net.parse_services("NAS=192.168.1.10:5000, plex.local:32400"),
                         [("NAS", "192.168.1.10", 5000), ("plex.local", "plex.local", 32400)])
        with self.assertRaises(ValueError):
            net.parse_services("NAS=192.168.1.10")
        with self.assertRaises(ValueError):
            net.validate_settings({**net.plugin.defaults, "services": "x=host:99999"})

    def test_gateway_from_the_routing_table(self):
        with tempfile.NamedTemporaryFile("w", suffix="route", delete=False) as table:
            table.write("Iface\tDestination\tGateway \tFlags\n"
                        "wlan0\t0004A8C0\t00000000\t0001\n"
                        "wlan0\t00000000\t0104A8C0\t0003\n")
        try:
            self.assertEqual(net.default_gateway(table.name), "192.168.4.1")
        finally:
            os.unlink(table.name)
        self.assertIsNone(net.default_gateway("/no/such/file"))

    def test_dns_query_is_well_formed(self):
        packet = net.dns_query("cloudflare.com", 0x1234)
        self.assertEqual(packet[:2], b"\x12\x34")
        self.assertIn(b"\x0acloudflare\x03com\x00", packet)


class MeasureTests(unittest.TestCase):
    def test_graph_and_loss(self):
        samples = [(NOW - 100, 10.0), (NOW - 50, None), (NOW - 5, 30.0)]
        columns = net.spark(samples, NOW)
        self.assertEqual(len(columns), 128)
        self.assertEqual(columns[-1], 30.0)
        self.assertIn(-1, columns)
        loss, _ = net.summarize(samples, NOW)
        self.assertEqual(loss, 33)

    def test_real_probe_against_a_local_listener(self):
        async def run():
            server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
            port = server.sockets[0].getsockname()[1]
            up = await net.tcp_time("127.0.0.1", port)
            server.close()
            await server.wait_closed()
            refused = await net.tcp_time("127.0.0.1", port)
            alive = await net.tcp_time("127.0.0.1", port, refused_is_up=True)
            return up, refused, alive
        up, refused, alive = asyncio.run(run())
        self.assertIsNotNone(up)
        self.assertIsNone(refused)          # a service that refuses is down
        self.assertIsNotNone(alive)         # a router that refuses still answered


class OutageTests(unittest.TestCase):
    def feed(self, results, events):
        settings = {**net.plugin.defaults, "router": "off", "dns_server": "off", "check_seconds": 5}
        feed = net.Feed(SimpleNamespace(settings=settings, emit_event=lambda *a: events.append(a) or True))
        answers = iter(results)

        async def internet(_):
            return next(answers)
        feed._internet = internet
        return feed

    def test_drop_takes_over_once_and_is_counted_when_back(self):
        events = []
        clock = [1000.0]
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}), \
                mock.patch.object(net.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(net.time, "time", lambda: NOW + clock[0]):
            feed = self.feed([12.0, None, None, None] + [None] * 8 + [13.0, 14.0], events)

            async def run():
                seen = []
                for _ in range(14):
                    seen.append((await feed.fetch()).data)
                    clock[0] += 5
                return seen
            seen = asyncio.run(run())
            self.assertTrue(seen[0]["online"])
            self.assertTrue(seen[1]["online"])           # one miss is not an outage
            self.assertFalse(seen[2]["online"])
            self.assertEqual(seen[-1]["drops_today"], 1)
            self.assertTrue(seen[-1]["online"])
            self.assertEqual([e[0] for e in events], ["network", "network"])   # down, then back
            self.assertTrue((Path(home) / net.STATE_FILE).exists())

    def test_checks_are_spaced_out(self):
        events, calls = [], []
        clock = [1000.0]
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home}), \
                mock.patch.object(net.time, "monotonic", lambda: clock[0]):
            feed = self.feed([10.0] * 10, events)
            original = feed._internet

            async def counted(settings):
                calls.append(1)
                return await original(settings)
            feed._internet = counted
            feed.context.settings["check_seconds"] = 20

            async def run():
                for _ in range(8):           # forty seconds of five-second rounds
                    await feed.fetch()
                    clock[0] += 5
            asyncio.run(run())
            self.assertEqual(len(calls), 2)


class ScreenTests(unittest.TestCase):
    def frames(self, data, times):
        module = net.Network()
        return [module.render(context(data, t)) for t in times]

    def test_cards_render_and_change(self):
        frames = self.frames(snapshot(), (1.5, 8, 14))
        self.assertEqual(len({frame.tobytes() for frame in frames}), 3)
        for frame in frames:
            self.assertEqual(frame.size, (128, 32))

    def test_offline_and_back(self):
        down = self.frames(snapshot(online=False, since=NOW - 130, ms=None), (1.5,))[0]
        self.assertTrue(any(r > 200 and g < 80 for r, g, b in zip(*[iter(down.tobytes())] * 3)))
        back = self.frames(snapshot(since=NOW - 20, last_outage=[NOW - 150, NOW - 20]), (8,))[0]
        self.assertTrue(back.getbbox())

    def test_nothing_yet(self):
        module = net.Network()
        self.assertFalse(module.available(context(None)))
        self.assertTrue(module.available(context(snapshot())))

    def test_long_names_never_run_into_the_time(self):
        name, _ = net.fit_name("Pi-hole admin page on the garage rack", 80)
        self.assertLessEqual(net.tiny_width(name), 80)
        self.assertFalse(name.endswith(" "))


if __name__ == "__main__":
    unittest.main()
