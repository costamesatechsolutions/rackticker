"""The network keeper's decisions: it must never disturb a working connection."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("network_keeper", Path(__file__).resolve().parents[1] / "deploy/rackticker-network.py")
KEEPER = importlib.util.module_from_spec(spec)
spec.loader.exec_module(KEEPER)


class KeeperDecisions(unittest.TestCase):
    def keeper(self, offline_for=None, setup=False):
        keeper = KEEPER.Keeper()
        keeper.offline_since = None if offline_for is None else 1000 - offline_for
        keeper.setup = setup
        return keeper

    def test_online_is_left_alone(self):
        self.assertEqual(self.keeper().decide(1000, True, ["home"]), "stay")
        self.assertEqual(self.keeper(offline_for=0).decide(1000, True, None), "stay")

    def test_a_short_dropout_is_waited_out(self):
        self.assertEqual(self.keeper(offline_for=120).decide(1000, False, ["home"]), "stay")
        self.assertEqual(self.keeper(offline_for=299).decide(1000, False, ["home"]), "stay")

    def test_setup_opens_after_five_minutes_away_or_quickly_on_first_boot(self):
        self.assertEqual(self.keeper(offline_for=300).decide(1000, False, ["home"]), "open")
        self.assertEqual(self.keeper(offline_for=90).decide(1000, False, []), "open")
        # Could not tell what is saved: take the gentle path.
        self.assertEqual(self.keeper(offline_for=120).decide(1000, False, None), "stay")

    def test_setup_closes_when_back_online_and_retries_the_saved_network(self):
        keeper = self.keeper(setup=True)
        self.assertEqual(keeper.decide(1000, True, ["home"]), "close")
        keeper.last_retry, keeper.last_visit = 1000 - 300, 0
        self.assertEqual(keeper.decide(1000, False, ["home"]), "retry")
        keeper.last_visit = 1000 - 30   # someone is on the setup page: do not pull it away
        self.assertEqual(keeper.decide(1000, False, ["home"]), "stay")
        keeper.request = ("home", "secret")
        self.assertEqual(keeper.decide(1000, False, ["home"]), "connect")

    def test_nmcli_escaped_fields(self):
        self.assertEqual(KEEPER.fields(r"802-11-wireless:Cafe\:Guest:wlan0"), ["802-11-wireless", "Cafe:Guest", "wlan0"])

    def test_setup_network_addresses_do_not_count_as_online(self):
        self.assertFalse(KEEPER.usable("10.42.0.1"))
        self.assertFalse(KEEPER.usable("169.254.3.4"))
        self.assertTrue(KEEPER.usable("192.168.4.170"))


class StuckAfterSetup(unittest.TestCase):
    """2026-12-15: after a router restart the Pi joined its Wi-Fi every retry but never
    got an address, and sat on the setup network for nine hours until it was rebooted."""

    def setUp(self):
        import tempfile
        names = ("nmcli", "online", "restart_wifi_driver", "reboot", "REBOOT_STATE", "time")
        self.saved = {name: getattr(KEEPER, name) for name in names}
        KEEPER.REBOOT_STATE = Path(tempfile.mkdtemp()) / "network-reboot"
        self.events = []
        self.results = []          # what each nmcli join returns, in order
        self.is_online = False

        def nmcli(*args, timeout=45):
            if "--wait" in args:
                self.events.append(("join", args[args.index("--wait") + 1]))
                return self.results.pop(0) if self.results else (4, "", "Error: Connection activation failed: IP configuration could not be reserved")
            return 0, "", ""
        KEEPER.nmcli = nmcli
        KEEPER.online = lambda known=None: (self.is_online, "home", "192.168.4.170") if self.is_online else (False, "", "")
        KEEPER.restart_wifi_driver = lambda: self.events.append("driver")
        KEEPER.reboot = lambda: self.events.append("reboot")

        class Clock:
            sleep = staticmethod(lambda seconds: None)
            monotonic = staticmethod(lambda: 5000.0)
            time = staticmethod(lambda: 1_800_000_000.0)
        KEEPER.time = Clock

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(KEEPER, name, value)

    def keeper(self):
        keeper = KEEPER.Keeper()
        keeper.open_setup = lambda: self.events.append("setup")
        keeper.close_setup = lambda: None
        return keeper

    def test_waits_longer_than_networkmanagers_dhcp(self):
        keeper = self.keeper()
        keeper.retry_saved(["home"])
        self.assertGreater(int(self.events[0][1]), 45)

    def test_no_address_restarts_the_driver_then_the_pi(self):
        keeper = self.keeper()
        for _ in range(KEEPER.STUCK_REBOOT - 1):
            keeper.retry_saved(["home"])
        self.assertEqual(self.events.count("driver"), KEEPER.STUCK_REBOOT - 1)
        self.assertNotIn("reboot", self.events)
        self.assertEqual(self.events[-1], "setup")
        keeper.retry_saved(["home"])
        self.assertEqual(self.events[-1], "reboot")

    def test_reboot_at_most_every_six_hours(self):
        KEEPER.REBOOT_STATE.write_text(str(1_800_000_000 - 3600))
        self.assertFalse(KEEPER.reboot_allowed(1_800_000_000))
        self.assertTrue(KEEPER.reboot_allowed(1_800_000_000 + KEEPER.REBOOT_COOLDOWN))
        keeper = self.keeper()
        keeper.stuck = 10
        keeper.retry_saved(["home"])
        self.assertNotIn("reboot", self.events)
        self.assertEqual(self.events[-1], "setup")

    def test_driver_restart_that_works_goes_back_online(self):
        keeper = self.keeper()
        keeper.stuck = 2
        original = KEEPER.restart_wifi_driver

        def restart():
            original()
            self.is_online = True
        KEEPER.restart_wifi_driver = restart
        keeper.retry_saved(["home"])
        self.assertEqual(self.events[-1], ("join", str(KEEPER.JOIN_WAIT)))
        self.assertEqual(keeper.stuck, 0)
        self.assertNotIn("setup", self.events)

    def test_wrong_network_never_restarts_anything(self):
        self.results = [(10, "", "Error: No network with SSID 'home' found")] * 8
        keeper = self.keeper()
        for _ in range(5):
            keeper.retry_saved(["home"])
        self.assertNotIn("driver", self.events)
        self.assertNotIn("reboot", self.events)

    def test_right_password_no_address_keeps_the_new_network(self):
        keeper = self.keeper()
        deleted = []
        nmcli = KEEPER.nmcli
        KEEPER.nmcli = lambda *args, timeout=45: deleted.append(args) if "delete" in args else nmcli(*args, timeout=timeout)
        keeper.request = ("home", "secret")
        keeper.connect()
        self.assertFalse([args for args in deleted if "home" in args])
        self.assertIn("no address", keeper.message)

    def test_a_phone_on_the_setup_network_holds_the_retry(self):
        keeper = KEEPER.Keeper()
        keeper.setup, keeper.last_retry, keeper.last_visit = True, 1000 - 300, 0
        keeper.clients = 1
        self.assertEqual(keeper.decide(1000, False, ["home"]), "stay")
        self.assertEqual(keeper.decide(1000 - 300 + KEEPER.MAX_HOLD, False, ["home"]), "retry")
        keeper.clients = 0
        self.assertEqual(keeper.decide(1000, False, ["home"]), "retry")


class ConnectedButDeaf(unittest.TestCase):
    """2026-12-31: for four hours the Wi-Fi kept its address and route while not one
    packet got through, and nothing noticed. Runs the real loop against a pretend radio."""

    def setUp(self):
        import tempfile
        names = ("nmcli", "addresses", "default_route", "answers", "neighbours", "rejoin_wifi", "restart_wifi_driver",
                 "reboot", "hotspot_clients", "STATE", "TIMEZONE_REQUEST", "REBOOT_STATE", "INSTALLING", "QUICK_BOOTS",
                 "BOOT_ID", "time")
        self.saved = {name: getattr(KEEPER, name) for name in names}
        folder = Path(tempfile.mkdtemp())
        for name in ("STATE", "TIMEZONE_REQUEST", "REBOOT_STATE", "INSTALLING", "QUICK_BOOTS", "BOOT_ID"):
            setattr(KEEPER, name, folder / name)
        self.now, self.events = 1000.0, []
        self.deaf = False            # no packet gets through
        self.associated = True       # address and route present
        self.router_up, self.peers = True, {}
        self.fixed_by = None
        test = self

        class Clock:
            sleep = staticmethod(lambda seconds: None)
            monotonic = staticmethod(lambda: test.now)
            time = staticmethod(lambda: 1_800_000_000.0 + test.now)
        KEEPER.time = Clock
        KEEPER.addresses = lambda: {"wlan0": ["192.168.4.170"]} if self.associated else {}
        self.route = "default via 192.168.4.1 dev wlan0 proto dhcp metric 600"
        KEEPER.default_route = lambda: self.route if self.associated else ""
        KEEPER.neighbours = lambda device: {"192.168.4.1": "FAILED", **self.peers}
        KEEPER.hotspot_clients = lambda: 0

        def answers(address, device):
            if self.deaf or not self.associated:
                return False
            return self.router_up if address == "192.168.4.1" else address in self.peers
        KEEPER.answers = answers

        def repair(name):
            def run():
                self.events.append((name, self.now - self.start))
                if self.fixed_by == name:
                    self.deaf = False
                return True
            return run
        KEEPER.rejoin_wifi, KEEPER.restart_wifi_driver = repair("rejoin"), repair("driver")

        def reboot():
            self.events.append(("reboot", self.now - self.start))
            KEEPER.REBOOT_STATE.write_text(str(KEEPER.time.time()))
        KEEPER.reboot = reboot

        def nmcli(*args, timeout=45):
            if "--active" in args:
                return 0, "802-11-wireless:home:wlan0" if self.associated else "", ""
            if "--wait" in args:
                return (0, "", "") if self.associated else (4, "", "Error: Connection activation failed")
            return 0, "802-11-wireless:old\n802-11-wireless:home", ""
        KEEPER.nmcli = nmcli
        self.keeper = KEEPER.Keeper()
        self.keeper.open_setup = lambda: (self.events.append(("setup", self.now - self.start)), setattr(self.keeper, "setup", True))
        self.start = self.now
        self.run_for(300)
        self.assertEqual(self.events, [])
        self.start = self.now

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(KEEPER, name, value)

    def run_for(self, seconds):
        for _ in range(int(seconds // KEEPER.TICK)):
            self.now += KEEPER.TICK
            self.keeper.tick()

    def names(self):
        return [name for name, _ in self.events]

    def test_a_deaf_radio_is_rejoined_then_reloaded_then_rebooted(self):
        self.deaf = True
        self.run_for(700)
        self.assertEqual(self.names(), ["rejoin", "driver", "reboot"])
        self.assertLessEqual(self.events[0][1], 260)
        self.assertLessEqual(self.events[-1][1], 680)

    def test_it_stops_at_the_first_repair_that_works(self):
        for repair, expected in (("rejoin", ["rejoin"]), ("driver", ["rejoin", "driver"])):
            self.events, self.deaf, self.fixed_by = [], True, repair
            self.run_for(3600)
            self.assertEqual(self.names(), expected)
            self.assertIsNone(self.keeper.silent_since)
            self.assertEqual(self.keeper.repaired, 0)

    def test_a_short_silence_is_left_alone(self):
        self.deaf = True
        self.run_for(170)
        self.deaf = False
        self.run_for(600)
        self.assertEqual(self.events, [])

    def test_a_router_that_is_away_while_others_answer_is_left_alone(self):
        self.router_up, self.peers = False, {"192.168.4.177": "STALE"}
        self.run_for(4 * 3600)
        self.assertEqual(self.events, [])

    def test_a_router_that_never_answered_is_left_alone(self):
        self.keeper = KEEPER.Keeper()
        self.deaf = True
        self.run_for(4 * 3600)
        self.assertEqual(self.events, [])

    def test_not_knowing_never_repairs(self):
        KEEPER.answers = lambda address, device: None
        self.run_for(4 * 3600)
        self.assertEqual(self.events, [])

    def test_a_cable_in_use_means_hands_off(self):
        self.route += "\ndefault via 192.168.4.1 dev eth0 metric 100"
        self.deaf = True
        self.run_for(3600)
        self.assertEqual(self.events, [])

    def test_wifi_plainly_gone_is_the_setup_networks_job(self):
        self.associated = False
        self.run_for(310)
        self.assertEqual(self.names(), ["setup"])

    def test_a_driver_restart_that_loses_the_wifi_still_ends_in_a_reboot(self):
        reload = KEEPER.restart_wifi_driver
        KEEPER.restart_wifi_driver = lambda: (reload(), setattr(self, "associated", False))
        self.deaf = True
        self.run_for(700)
        self.assertEqual(self.names(), ["rejoin", "driver", "reboot"])

    def test_a_driver_that_will_not_unload_still_ends_in_a_reboot(self):
        import subprocess

        def stuck():
            self.events.append(("driver", self.now))
            raise subprocess.TimeoutExpired("modprobe", 30)
        KEEPER.restart_wifi_driver = stuck
        self.deaf = True
        self.run_for(700)
        self.assertEqual(self.names(), ["rejoin", "driver", "reboot"])

    def test_one_reboot_in_six_hours_and_setup_opens_if_the_wifi_is_lost(self):
        KEEPER.REBOOT_STATE.write_text(str(KEEPER.time.time()))
        self.deaf = True
        self.run_for(5 * 3600)
        self.assertNotIn("reboot", self.names())
        self.assertGreater(self.names().count("driver"), 5)   # keeps trying
        self.run_for(2 * 3600)
        self.assertEqual(self.names().count("reboot"), 1)
        self.events.clear()
        self.associated = False
        self.run_for(1800)
        self.assertEqual(self.names()[-1], "setup")

    def test_an_update_being_installed_is_not_interrupted(self):
        KEEPER.INSTALLING.write_text("")
        self.deaf = True
        self.run_for(1200)
        self.assertEqual(self.events, [])


class AskingTheRouter(unittest.TestCase):
    def setUp(self):
        self.saved = {name: getattr(KEEPER, name) for name in ("subprocess", "neighbours", "time", "default_route")}
        self.sent, self.states = [], ["FAILED"]
        self.result = (1, "")
        import subprocess, types

        def run(args, **kwargs):
            self.sent.append(args)
            if isinstance(self.result, Exception):
                raise self.result
            return types.SimpleNamespace(returncode=self.result[0], stdout=self.result[1], stderr="")
        KEEPER.subprocess = types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired)
        KEEPER.time = types.SimpleNamespace(sleep=lambda seconds: None)
        KEEPER.neighbours = lambda device: {"192.168.4.1": self.states.pop(0) if len(self.states) > 1 else self.states[0]}

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(KEEPER, name, value)

    def ask(self):
        return KEEPER.answers("192.168.4.1", "wlan0")

    def test_ping_and_arp(self):
        self.result = (0, "")
        self.assertIs(self.ask(), True)
        self.result = (1, "")                 # ignores pings, still answers ARP
        self.states = ["DELAY", "PROBE", "REACHABLE"]
        self.assertIs(self.ask(), True)
        self.states = ["DELAY", "PROBE", "FAILED"]
        self.assertIs(self.ask(), False)
        self.result = FileNotFoundError("ping")
        self.assertIsNone(self.ask())
        self.result = (2, "ping: bad option")
        self.assertIsNone(self.ask())

    def test_only_a_wifi_router_counts(self):
        for route, expected in (("default via 192.168.4.1 dev wlan0 metric 600", ("192.168.4.1", "wlan0")),
                                ("default via 192.168.4.1 dev eth0", None), ("default dev tun0 scope link", None), ("", None)):
            KEEPER.default_route = lambda: route
            self.assertEqual(KEEPER.wifi_router(), expected)

    def test_rejoin_asks_wpa_supplicant(self):
        import socket, tempfile, threading
        folder = Path(tempfile.mkdtemp(dir="/tmp"))
        saved = KEEPER.WPA_CONTROL, KEEPER.STATE
        KEEPER.WPA_CONTROL, KEEPER.STATE = folder / "wlan0", folder / "run" / "network.json"
        self.assertFalse(KEEPER.rejoin_wifi())   # nobody there
        server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        server.bind(str(KEEPER.WPA_CONTROL))
        heard = []

        def serve():
            data, sender = server.recvfrom(64)
            heard.append(data)
            server.sendto(b"OK\n", sender)
        threading.Thread(target=serve, daemon=True).start()
        try:
            self.assertTrue(KEEPER.rejoin_wifi())
            self.assertEqual(heard, [b"REASSOCIATE"])
        finally:
            server.close()
            KEEPER.WPA_CONTROL, KEEPER.STATE = saved


class HotspotClients(unittest.TestCase):
    def test_counts_stations_from_wpa_supplicant(self):
        import os, socket, tempfile, threading
        folder = Path(tempfile.mkdtemp(dir="/tmp"))
        saved = KEEPER.WPA_CONTROL, KEEPER.STATE
        KEEPER.WPA_CONTROL, KEEPER.STATE = folder / "wlan0", folder / "run" / "network.json"
        server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        server.bind(str(KEEPER.WPA_CONTROL))
        stations = [b"aa:bb:cc:dd:ee:01\nflags=[AUTH]", b"aa:bb:cc:dd:ee:02\nflags=[AUTH]", b"FAIL\n"]

        def serve():
            for reply in stations:
                _, sender = server.recvfrom(64)
                server.sendto(reply, sender)
        threading.Thread(target=serve, daemon=True).start()
        try:
            self.assertEqual(KEEPER.hotspot_clients(), 2)
            self.assertFalse(list((folder / "run").glob("wpa-*")))   # its own socket is cleaned up
        finally:
            server.close()
            KEEPER.WPA_CONTROL, KEEPER.STATE = saved


class KeeperCost(unittest.TestCase):
    """While the network is up, a tick does not ask NetworkManager anything."""

    def setUp(self):
        import tempfile
        self.saved = {name: getattr(KEEPER, name) for name in
                      ("addresses", "default_route", "nmcli", "answers", "STATE", "TIMEZONE_REQUEST")}
        self.monotonic = KEEPER.time.monotonic
        folder = Path(tempfile.mkdtemp())
        KEEPER.STATE, KEEPER.TIMEZONE_REQUEST = folder / "network.json", folder / "timezone"
        self.address = "192.168.4.170"
        KEEPER.addresses = lambda: {"wlan0": [self.address]}
        KEEPER.default_route = lambda: "default via 192.168.4.1 dev wlan0"
        self.calls, self.asked = [], 0

        def answers(address, device):
            self.asked += 1
            return True
        KEEPER.answers = answers

        def nmcli(*args, timeout=45):
            self.calls.append(args)
            if "--active" in args:
                return 0, "802-11-wireless:home:wlan0\n", ""
            return 0, "802-11-wireless:home\n", ""
        KEEPER.nmcli = nmcli

    def tearDown(self):
        for name, value in self.saved.items():
            setattr(KEEPER, name, value)
        KEEPER.time.monotonic = self.monotonic

    def test_online_ticks_reuse_the_network_name(self):
        import json
        keeper = KEEPER.Keeper()
        keeper.settled = True
        for second in range(0, 290, 10):
            KEEPER.time.monotonic = lambda second=second: 1000.0 + second
            keeper.tick()
        self.assertEqual(len(self.calls), 1)          # once, not three times a tick
        self.assertEqual(self.asked, 5)               # and the router once a minute
        self.assertEqual(json.loads(KEEPER.STATE.read_text())["ssid"], "home")
        self.address = "192.168.4.99"                 # a new address: ask again
        keeper.tick()
        self.assertEqual(len(self.calls), 2)


class UnitTests(unittest.TestCase):
    def test_no_two_services_share_a_runtime_directory(self):
        """systemd re-owns a RuntimeDirectory when its unit starts: sharing one cost the
        display its permission to reach the panel."""
        import re
        seen = {}
        for unit in (Path(__file__).resolve().parents[1] / "deploy").glob("*.service"):
            for name in re.findall(r"^RuntimeDirectory=(\S+)", unit.read_text(), re.MULTILINE):
                self.assertNotIn(name, seen, f"{unit.name} and {seen.get(name)} share /run/{name}")
                seen[name] = unit.name


class QuickBootTests(unittest.TestCase):
    def test_three_quick_unplugs_clear_the_password(self):
        import tempfile
        folder = Path(tempfile.mkdtemp())
        KEEPER.QUICK_BOOTS, KEEPER.ACCESS = folder / "quick-boots", folder / "access.json"
        KEEPER.ACCESS.write_text("{}")
        self.assertEqual(KEEPER.count_quick_boot("boot-1"), "")
        self.assertEqual(KEEPER.count_quick_boot("boot-1"), "")   # a restart, not a power-up
        self.assertEqual(KEEPER.count_quick_boot("boot-2"), "")
        self.assertTrue(KEEPER.ACCESS.exists())
        self.assertEqual(KEEPER.count_quick_boot("boot-3"), "PASSWORD CLEARED")
        self.assertFalse(KEEPER.ACCESS.exists())
        self.assertEqual(KEEPER.QUICK_BOOTS.read_text(), "0 boot-3")
