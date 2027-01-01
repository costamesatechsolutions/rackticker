#!/usr/bin/python3
"""RackTicker's network keeper: Wi-Fi setup without a keyboard, screen or SSH.

Runs as root under systemd (rackticker-network.service), beside the display.

* First boot with no Wi-Fi saved: after a short grace it opens the
  "RackTicker-Setup" network. Join it with a phone, a setup page opens, pick your
  Wi-Fi and type its password. The panel shows the steps while this is on.
* Wi-Fi lost for five minutes (router swapped, password changed, moved house):
  the same setup network comes up, and every few minutes it tries the saved
  Wi-Fi again, so when the old network returns it reconnects by itself.
  It holds off while a phone is joined to the setup network, so nobody is
  thrown off mid-setup.
* Joined the Wi-Fi but no address came (seen after a router restart: the Pi 3's
  Broadcom driver can stop passing traffic once it has run the setup network):
  it restarts the Wi-Fi driver and tries again, and if that keeps failing it
  restarts the Pi, at most once every six hours.
* Wi-Fi that looks connected but carries nothing (the radio goes deaf: the address
  and the route stay, no packet gets through): once the router has answered, it is
  asked again every minute. After three minutes of silence from it and from every
  other device on the network, it rejoins the Wi-Fi; after five it restarts the
  Wi-Fi driver; after ten it restarts the Pi, at most once every six hours.
* Wi-Fi working but the internet down: nothing to set up, so it stays put.

It never touches a working connection. "Online" means a default route through
something other than its own setup network, or an active Wi-Fi connection with a
real address; setup opens only when neither holds for the whole grace period.
`--check` prints what it sees and what it would do, and changes nothing.
"""
from __future__ import annotations

import html
import http.server
import ipaddress
import re
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs

HOTSPOT = "RackTicker-Setup"
AP_IP = "10.42.0.1"
STATE = Path("/run/rackticker-network/network.json")
DNS_CONF = Path("/etc/NetworkManager/dnsmasq-shared.d/rackticker-portal.conf")
BOOT_GRACE = 90          # seconds after start before setup opens when nothing is saved
DROP_GRACE = 300         # seconds offline before setup opens when a network is saved
RETRY_SAVED = 240        # seconds between tries of the saved network while in setup
QUIET_AFTER_VISIT = 180  # do not drop the setup network while someone is using the page
TICK = 10
JOIN_WAIT = 75           # NetworkManager allows DHCP 45 s: wait for the address, not just the join
MAX_HOLD = 900           # a phone on the setup network delays a retry, but not past this
STUCK_REBOOT = 3         # retries that joined but got no address, even after a driver restart
REBOOT_COOLDOWN = 6 * 3600
REBOOT_STATE = Path("/var/lib/rackticker/network-reboot")
INSTALLING = Path("/run/rackticker-install/busy")
WPA_CONTROL = Path("/run/wpa_supplicant/wlan0")
ROUTER_CHECK = 60        # seconds between "does the router answer?" while it does
SILENT_REJOIN = 180      # seconds without any answer before rejoining the Wi-Fi...
SILENT_DRIVER = 300      # ...before restarting its driver...
SILENT_REBOOT = 600      # ...and before restarting the Pi
# While the network is up, a tick costs two quick `ip` calls. Asking NetworkManager
# (each nmcli is ~0.1 s of CPU on a Pi 3A+, three a tick) for the network's name is
# only done this often, or when the address changes: it was hours of CPU a week.
NAME_SECONDS = 300
# Forgot the control page's password and no SSH? Unplug RackTicker as soon as its
# panel lights up, three times in a row: the next start clears the password.
QUICK_BOOTS = Path("/var/lib/rackticker/quick-boots")
TIMEZONE_REQUEST = Path("/var/lib/rackticker/timezone")   # the page asks; this applies it
ACCESS = Path("/var/lib/rackticker/access.json")
SETTLED = 90   # seconds of running that mean "this was not a quick unplug"


BOOT_ID = Path("/proc/sys/kernel/random/boot_id")


def count_quick_boot(boot=None):
    """Count this power-up (restarts of this service within one boot do not count);
    on the third quick one in a row, clear the password."""
    try:
        boot = boot or BOOT_ID.read_text().strip()
    except OSError:
        return ""
    try:
        count_text, _, last = QUICK_BOOTS.read_text().strip().partition(" ")
        count = int(count_text or 0)
    except (OSError, ValueError):
        count, last = 0, ""
    if last == boot:
        return ""   # the same boot: a service restart, not an unplug
    count += 1
    if count >= 3:
        cleared = ACCESS.exists()
        ACCESS.unlink(missing_ok=True)
        count = 0
        notice = "PASSWORD CLEARED" if cleared else ""
    else:
        notice = ""
    try:
        QUICK_BOOTS.parent.mkdir(parents=True, exist_ok=True)
        with open(QUICK_BOOTS, "w") as stream:
            stream.write(f"{count} {boot}")
            stream.flush()
            os.fsync(stream.fileno())   # a power cut comes next: make it stick
    except OSError:
        pass
    return notice


def log(message):
    print(f"network keeper: {message}", flush=True)


def nmcli(*args, timeout=45):
    try:
        done = subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
        return done.returncode, done.stdout.strip(), done.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


def fields(line):
    """Split `nmcli -t -e yes` output, where colons inside values are escaped."""
    parts, current, index = [], [], 0
    while index < len(line):
        if line[index] == "\\" and index + 1 < len(line):
            current.append(line[index + 1])
            index += 2
            continue
        if line[index] == ":":
            parts.append("".join(current))
            current = []
        else:
            current.append(line[index])
        index += 1
    parts.append("".join(current))
    return parts


def usable(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and not (ip.is_loopback or ip.is_link_local or address.startswith("10.42."))


def addresses():
    """{device: [IPv4 addresses]} for every interface but loopback."""
    found = {}
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return found
    for line in out.splitlines():
        parts = line.split()
        if len(parts) > 3 and parts[2] == "inet" and parts[1] != "lo":
            address = parts[3].split("/")[0]
            if usable(address):
                found.setdefault(parts[1], []).append(address)
    return found


def default_route():
    try:
        out = subprocess.run(["ip", "-4", "route", "show", "default"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.strip()


def wifi_router():
    """(router, device) when Wi-Fi is the only way out, else None: with a cable or
    another route in use, a quiet Wi-Fi is not ours to repair."""
    routes = [line.split() for line in default_route().splitlines()]
    found = set()
    for parts in routes:
        if "via" not in parts or "dev" not in parts:
            return None
        found.add((parts[parts.index("via") + 1], parts[parts.index("dev") + 1]))
    if len(found) != 1:
        return None
    router, device = found.pop()
    return (router, device) if device.startswith("wlan") and usable(router) else None


def neighbours(device):
    """{IPv4 address: state} of the devices this Pi has talked to on `device`."""
    try:
        out = subprocess.run(["ip", "-4", "neigh", "show", "dev", device], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return {line.split()[0]: line.split()[-1] for line in out.splitlines() if line.strip()}


def answers(address, device):
    """True, False, or None when it cannot be told. A router may ignore pings, but it
    has to answer ARP to work at all, so that counts as an answer too."""
    try:
        done = subprocess.run(["ping", "-n", "-c", "2", "-W", "2", "-I", device, address],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode == 0:
        return True
    if done.returncode != 1 and "nreachable" not in done.stdout + done.stderr:
        return None   # ping itself failed (1 is "no reply")
    for _ in range(8):   # the kernel takes a few seconds to re-check an address it knew
        state = neighbours(device).get(address, "")
        if state == "REACHABLE":
            return True
        if state in ("PERMANENT", "NOARP"):
            return None   # fixed by hand: says nothing about who is there
        if state not in ("DELAY", "PROBE"):
            return False
        time.sleep(1)
    return False


def others_answer(router, device):
    """Does any other device on the network answer? Then the Wi-Fi works and it is the
    router that is away (restarting, updating): nothing to repair here."""
    known = [address for address in neighbours(device) if address != router and usable(address)]
    return any(answers(address, device) for address in known[:5])


def traffic(device):
    """The radio's packet counters, for the log: they show whether it went deaf."""
    counts = []
    for name in ("rx_packets", "tx_packets", "rx_errors", "tx_errors", "tx_dropped"):
        try:
            counts.append(f"{name} {Path('/sys/class/net', device, 'statistics', name).read_text().strip()}")
        except OSError:
            pass
    return ", ".join(counts)


def active():
    """[(type, name, device)] of active NetworkManager connections."""
    code, out, _ = nmcli("-t", "-e", "yes", "-f", "TYPE,NAME,DEVICE", "con", "show", "--active")
    return [tuple(fields(line)[:3]) for line in out.splitlines()] if code == 0 else None


def online(known=None):
    """(online, ssid, address). Conservative: any sign of a working network counts.
    `known` is an earlier (ssid, address): while the route and address are unchanged,
    its network name is used instead of asking NetworkManager again."""
    found = addresses()
    if known and default_route() and any(known[1] in ips for ips in found.values()):
        return True, known[0], known[1]
    connections = active()
    ssid = next((name for kind, name, _ in connections or [] if "wireless" in kind and name != HOTSPOT), "")
    address = next((ips[0] for ips in found.values() if ips), "")
    if default_route() and address:
        return True, ssid, address
    if ssid and address:
        return True, ssid, address
    if connections is None and address:   # nmcli failed: trust the address, never tear down
        return True, ssid, address
    return False, "", ""


def saved():
    code, out, _ = nmcli("-t", "-e", "yes", "-f", "TYPE,NAME", "con", "show")
    if code != 0:
        return None   # unknown: behave as if something is saved (the gentler path)
    return [fields(line)[1] for line in out.splitlines() if "wireless" in fields(line)[0] and fields(line)[1] != HOTSPOT]


def scan():
    """[(ssid, signal, secured)] strongest first, taken before the setup network starts."""
    nmcli("dev", "wifi", "rescan", timeout=20)
    time.sleep(3)
    code, out, _ = nmcli("-t", "-e", "yes", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list", timeout=20)
    best = {}
    for line in out.splitlines() if code == 0 else []:
        ssid, signal, security = (fields(line) + ["", "", ""])[:3]
        if ssid and ssid != HOTSPOT:
            best[ssid] = max(best.get(ssid, (0, security)), (int(signal or 0), security))
    return sorted(((s, v[0], bool(v[1] and v[1] != "--")) for s, v in best.items()), key=lambda row: -row[1])[:20]


def hotspot_clients():
    """How many phones are joined to the setup network (asks wpa_supplicant, which runs it)."""
    local = STATE.parent / f"wpa-{os.getpid()}"
    try:
        local.parent.mkdir(parents=True, exist_ok=True)
        local.unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as control:
            control.bind(str(local))
            control.settimeout(2)
            control.connect(str(WPA_CONTROL))
            count, reply = 0, b""
            control.send(b"STA-FIRST")
            reply = control.recv(4096)
            while re.match(rb"^[0-9a-f]{2}(:[0-9a-f]{2}){5}", reply) and count < 32:
                count += 1
                control.send(b"STA-NEXT " + reply[:17])
                reply = control.recv(4096)
            return count
    except OSError:
        pass
    finally:
        try:
            local.unlink(missing_ok=True)
        except OSError:
            pass
    # No control socket: a phone that talked to us recently still counts.
    try:
        out = subprocess.run(["ip", "neigh", "show", "dev", "wlan0"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return 0
    return sum(1 for line in out.splitlines()
               if line.startswith("10.42.") and re.search(r"REACHABLE|DELAY|PROBE", line))


def rejoin_wifi():
    """Leave and rejoin the access point, keeping the address: the gentlest repair."""
    local = STATE.parent / f"wpa-rejoin-{os.getpid()}"
    try:
        local.parent.mkdir(parents=True, exist_ok=True)
        local.unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as control:
            control.bind(str(local))
            control.settimeout(5)
            control.connect(str(WPA_CONTROL))
            control.send(b"REASSOCIATE")
            return control.recv(4096).strip() == b"OK"
    except OSError:
        return False
    finally:
        try:
            local.unlink(missing_ok=True)
        except OSError:
            pass


def restart_wifi_driver():
    """Unload and reload the Wi-Fi driver: what a reboot fixed, without the reboot."""
    try:
        module = Path("/sys/class/net/wlan0/device/driver/module").resolve().name
    except OSError:
        module = ""
    module = module or "brcmfmac"
    for name in (f"{module}_wcc", module):
        if Path(f"/sys/module/{name}").exists():
            subprocess.run(["modprobe", "-r", name], capture_output=True, timeout=30)
    subprocess.run(["modprobe", module], capture_output=True, timeout=30)
    for _ in range(30):
        if Path("/sys/class/net/wlan0").exists():
            break
        time.sleep(1)
    time.sleep(5)   # NetworkManager takes the new device over


def reboot_allowed(now_wall=None):
    now_wall = now_wall or time.time()
    try:
        last = float(REBOOT_STATE.read_text().strip() or 0)
    except (OSError, ValueError):
        last = 0.0
    return not (0 <= now_wall - last < REBOOT_COOLDOWN)


def reboot():
    try:
        REBOOT_STATE.parent.mkdir(parents=True, exist_ok=True)
        with open(REBOOT_STATE, "w") as stream:
            stream.write(str(int(time.time())))
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        return   # without a record of it, a reboot could repeat: do not
    subprocess.run(["systemctl", "reboot", "--no-block"], timeout=15)


class Keeper:
    def __init__(self):
        self.started = time.monotonic()
        self.offline_since = None
        self.setup = False
        self.networks = []
        self.last_retry = 0.0
        self.last_visit = 0.0
        self.request = None       # (ssid, password) from the setup page
        self.message = ""
        self.lock = threading.Lock()
        self.portal = None
        self.notice = ""          # shown on the panel's start-up screen
        self.settled = False
        self.known = None         # (ssid, address) last read from NetworkManager
        self.known_at = 0.0
        self.stuck = 0            # retries in a row that joined but got no address
        self.clients = 0          # phones joined to the setup network
        self.router = None        # (router, device) that has answered since this started
        self.router_at = 0.0      # when it was last asked
        self.silent_since = None  # when it stopped answering
        self.repaired = 0         # repairs tried in this silence: 1 rejoined, 2 driver restarted
        self.wifi_name = ""       # the saved network in use, to go back to

    # --- decisions ---------------------------------------------------------------

    def decide(self, now, is_online, profiles):
        """What to do this tick: "stay", "open", "close", "retry" or "connect"."""
        if self.setup:
            if is_online:
                return "close"
            if self.request:
                return "connect"
            if profiles and now - self.last_retry >= RETRY_SAVED and now - self.last_visit >= QUIET_AFTER_VISIT:
                if self.clients and now - self.last_retry < MAX_HOLD:
                    return "stay"   # someone is joined to the setup network: do not pull it away
                return "retry"
            return "stay"
        if is_online:
            return "stay"
        grace = DROP_GRACE if profiles is None or profiles else BOOT_GRACE
        offline_for = now - (self.offline_since or now)
        return "open" if offline_for >= grace else "stay"

    # --- actions -------------------------------------------------------------------

    def open_setup(self):
        self.networks = scan()
        DNS_CONF.parent.mkdir(parents=True, exist_ok=True)
        DNS_CONF.write_text(f"address=/#/{AP_IP}\n")   # every name answers with the setup page
        nmcli("con", "delete", HOTSPOT)
        nmcli("con", "add", "type", "wifi", "ifname", "wlan0", "con-name", HOTSPOT, "autoconnect", "no",
              "ssid", HOTSPOT, "mode", "ap", "802-11-wireless.band", "bg", "ipv4.method", "shared",
              "ipv4.addresses", f"{AP_IP}/24", "ipv6.method", "disabled")
        code, _, error = nmcli("con", "up", HOTSPOT)
        if code != 0:
            self.message = f"Could not start the setup network: {error}"
            return
        self.setup = True
        self.last_retry = time.monotonic()
        self.start_portal()
        log("setup network on" + (f" ({self.message})" if self.message else ""))

    def close_setup(self):
        self.stop_portal()
        nmcli("con", "down", HOTSPOT)
        nmcli("con", "delete", HOTSPOT)
        DNS_CONF.unlink(missing_ok=True)
        self.setup = False

    @staticmethod
    def join(*args):
        """"ok", "no-address" (joined the Wi-Fi, no address came) or "failed"."""
        code, _, error = nmcli("--wait", str(JOIN_WAIT), *args, timeout=JOIN_WAIT + 20)
        for _ in range(5):
            if online()[0]:
                return "ok"
            time.sleep(1)
        if code == 0 or "IP configuration" in error:
            return "no-address"
        log(f"could not join: {error or code}")
        return "failed"

    def join_saved(self, profiles):
        worst = "failed"
        for name in profiles:
            result = self.join("con", "up", "id", name)
            if result == "ok":
                return "ok"
            if result == "no-address":
                worst = result
        return worst

    def joined(self, what):
        log(f"back on {what}")
        self.message, self.stuck = "", 0

    def retry_saved(self, profiles):
        """Drop the setup network for a moment and try each saved Wi-Fi."""
        self.last_retry = time.monotonic()
        self.close_setup()
        result = self.join_saved(profiles)
        if result == "no-address":
            log("joined the saved Wi-Fi but no address came: restarting the Wi-Fi driver")
            restart_wifi_driver()
            result = self.join_saved(profiles)
        if result == "ok":
            self.joined("the saved Wi-Fi")
            return
        self.stuck = self.stuck + 1 if result == "no-address" else 0
        if self.stuck >= STUCK_REBOOT and reboot_allowed():
            log(f"joined the saved Wi-Fi {self.stuck} times with no address, even after a driver restart: restarting the Pi")
            reboot()
            return
        self.open_setup()

    def connect(self):
        with self.lock:
            ssid, password = self.request
            self.request = None
        log(f"setup page asked to join {ssid!r}")
        self.close_setup()
        args = ["dev", "wifi", "connect", ssid, "ifname", "wlan0"]
        if password:
            args += ["password", password]
        result = self.join(*args)
        if result == "no-address":
            log(f"joined {ssid!r} but no address came: restarting the Wi-Fi driver")
            restart_wifi_driver()
            result = self.join(*args)
        if result == "ok":
            self.joined(repr(ssid))
            return
        if result == "no-address":
            # The password worked: keep it. The next retry tries again (and restarts the Pi if it must).
            self.message = f"Joined {ssid} but it gave no address. Retrying by itself; restart your router if this stays"
        else:
            nmcli("con", "delete", "id", ssid)   # a wrong password leaves a profile that can never work
            self.message = f"Could not join {ssid}: check the password and try again"
        self.open_setup()

    # --- connected, but nothing gets through --------------------------------------

    def watch_router(self, now, is_online, ssid):
        """Repair a Wi-Fi that looks connected but carries nothing (2026-12-31: four
        hours of it, until someone pulled the plug)."""
        if self.setup or not is_online and not self.repaired:
            # The Wi-Fi is plainly gone (not by our own repair): the setup network's job.
            self.silent_since, self.repaired = None, 0
            return
        self.wifi_name = ssid or self.wifi_name
        if is_online:
            if self.silent_since is None and self.router_at and now - self.router_at < ROUTER_CHECK:
                return
            self.router_at = now
            route = wifi_router()
            if not route:
                self.router, self.silent_since, self.repaired = None, None, 0
                return
            answer = answers(*route)
            if answer is None:
                return   # cannot tell: never act on that
            if answer:
                if self.silent_since is not None:
                    log(f"the router answers again after {now - self.silent_since:.0f} s"
                        + (", " + ("rejoining the Wi-Fi", "restarting the Wi-Fi driver")[self.repaired - 1] + " fixed it"
                           if self.repaired else " by itself"))
                self.router, self.silent_since, self.repaired = route, None, 0
                return
            if route != self.router:
                self.silent_since, self.repaired = None, 0
                return   # this router has never answered: silence from it means nothing
            if self.silent_since is None:
                self.silent_since = now
                log(f"Wi-Fi looks connected but the router does not answer ({traffic(route[1])})")
                return
        self.repair(now - self.silent_since, now)

    def repair(self, silent, now):
        step = (SILENT_REJOIN, SILENT_DRIVER, SILENT_REBOOT)[self.repaired]
        if silent < step or INSTALLING.exists():
            return
        device = self.router[1]
        if others_answer(*self.router):
            log("the router does not answer but other devices do: the Wi-Fi works, leaving it alone")
            self.silent_since, self.repaired = now, 0   # look again after another full wait
            return
        if self.repaired == 0:
            self.repaired = 1
            log(f"nothing on the network answers for {silent:.0f} s ({traffic(device)}): "
                + ("rejoining the Wi-Fi" if rejoin_wifi() else "could not ask the Wi-Fi to rejoin"))
        elif self.repaired == 1:
            self.repaired = 2
            log(f"still nothing after {silent:.0f} s ({traffic(device)}): restarting the Wi-Fi driver")
            try:
                restart_wifi_driver()
            except (OSError, subprocess.SubprocessError) as exc:
                log(f"the Wi-Fi driver did not restart: {exc}")
            self.known = None
            names = saved() or []
            result = self.join_saved(sorted(names, key=lambda name: name != self.wifi_name) or [self.wifi_name])
            log({"ok": "the Wi-Fi is connected again: checking the router",
                 "no-address": "joined the Wi-Fi but no address came"}.get(result, "the Wi-Fi did not come back"))
        elif reboot_allowed():
            log(f"still nothing after {silent:.0f} s and a driver restart: restarting the Pi")
            reboot()
            self.silent_since, self.repaired = now, 0   # if it could not, start over
        else:
            log("still nothing, and the Pi was restarted for this less than six hours ago: starting over")
            self.silent_since, self.repaired = now, 0

    # --- the setup page ------------------------------------------------------------

    def start_portal(self):
        keeper = self

        class Page(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                now = time.monotonic()
                if now - keeper.last_visit > 120:
                    log("setup page opened")
                keeper.last_visit = now
                self.reply(keeper.page())

            def do_POST(self):
                keeper.last_visit = time.monotonic()
                length = min(int(self.headers.get("Content-Length") or 0), 4096)
                form = parse_qs(self.rfile.read(length).decode(errors="replace"))
                ssid = (form.get("ssid") or form.get("other") or [""])[0].strip()
                if form.get("other", [""])[0].strip():
                    ssid = form["other"][0].strip()
                password = (form.get("password") or [""])[0]
                if not ssid or len(ssid) > 32 or len(password) > 63:
                    log("setup page sent without a network name")
                    self.reply(keeper.page("Pick a network (or type its name) and try again"))
                    return
                with keeper.lock:
                    keeper.request = (ssid, password)
                host = socket.gethostname().split(".")[0]
                self.reply(f"""<h1>Joining {html.escape(ssid)}…</h1>
<p>The setup network closes now. Put your phone back on <b>{html.escape(ssid)}</b>, then open
<a href="http://{host}.local:8081">http://{host}.local:8081</a>. The panel shows its address too.</p>
<p>If the password was wrong, <b>{HOTSPOT}</b> comes back in a minute or two: join it and try again.</p>""")

            def reply(self, body):
                page = f"""<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>RackTicker setup</title><style>body{{font:16px system-ui;max-width:480px;margin:24px auto;padding:0 16px;
background:#f6f1e7;color:#1d1b16}}button,input,select{{font:inherit;padding:10px;width:100%;box-sizing:border-box;
margin:6px 0}}button{{background:#e0561c;color:#fff;border:0;border-radius:6px}}</style>{body}"""
                data = page.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        class Server(http.server.ThreadingHTTPServer):
            allow_reuse_address = True

        for _ in range(10):   # the address appears a moment after the network comes up
            try:
                self.portal = Server((AP_IP, 80), Page)
                break
            except OSError:
                time.sleep(1)
        if self.portal:
            threading.Thread(target=self.portal.serve_forever, daemon=True).start()

    def stop_portal(self):
        if self.portal:
            self.portal.shutdown()
            self.portal.server_close()
            self.portal = None

    def page(self, note=""):
        note = note or self.message
        options = "".join(f'<option value="{html.escape(ssid)}">{html.escape(ssid)}'
                          f'{" 🔒" if secured else ""} ({signal}%)</option>' for ssid, signal, secured in self.networks)
        return f"""<h1>RackTicker Wi-Fi</h1>{f'<p style="color:#b3261e">{html.escape(note)}</p>' if note else ''}
<form method=post><label>Network<select name=ssid>{options}</select></label>
<label>Not listed? Type its name<input name=other maxlength=32 autocapitalize=off></label>
<label>Password<input name=password type=password maxlength=63 autocomplete=off></label>
<button>Connect</button></form>
<p>RackTicker remembers this network. If it is ever away for five minutes, this page comes back.</p>"""

    # --- the loop --------------------------------------------------------------------

    def publish(self, is_online, ssid, address):
        STATE.parent.mkdir(parents=True, exist_ok=True)
        mode = "online" if is_online else "setup" if self.setup else "offline"
        body = {"mode": mode, "ssid": ssid, "address": address, "hotspot": HOTSPOT, "notice": self.notice,
                "portal": f"http://{AP_IP}", "message": self.message, "at": int(time.time())}
        temporary = STATE.with_suffix(".tmp")
        temporary.write_text(json.dumps(body))
        temporary.chmod(0o644)
        temporary.replace(STATE)

    @staticmethod
    def apply_timezone():
        """Set the clock's time zone when the page asks: it cannot do this itself."""
        try:
            wanted = TIMEZONE_REQUEST.read_text().strip()
        except OSError:
            return
        TIMEZONE_REQUEST.unlink(missing_ok=True)
        if not re.fullmatch(r"[A-Za-z0-9+_/-]{1,64}", wanted) or not Path("/usr/share/zoneinfo", wanted).is_file():
            print(f"ignoring time zone {wanted!r}")
            return
        print(f"setting the time zone to {wanted}")
        subprocess.run(["timedatectl", "set-timezone", wanted], timeout=30)
        subprocess.run(["systemctl", "restart", "--no-block", "rackticker"])   # clocks read it at start

    def tick(self, act=True):
        now = time.monotonic()
        if act:
            self.apply_timezone()
        if act and not self.settled and now - self.started >= SETTLED:
            self.settled = True   # running a while: the next start is not a quick unplug
            try:
                boot = BOOT_ID.read_text().strip()
                QUICK_BOOTS.write_text(f"0 {boot}")
            except OSError:
                pass
        is_online, ssid, address = self.status(now)
        # A repair in progress may drop the Wi-Fi: let it finish before setup can open.
        self.offline_since = None if is_online or self.repaired else (self.offline_since or now)
        # What is saved only matters when there is no network, or setup is open.
        profiles = saved() if self.setup or not is_online or not act else None
        self.clients = hotspot_clients() if self.setup else 0
        action = self.decide(now, is_online, profiles)
        if not act:
            return action, is_online, ssid, address, profiles
        if action == "open":
            log("no network for a while: opening the setup network")
            self.open_setup()
        elif action == "close":
            self.close_setup()
        elif action == "retry":
            self.retry_saved(profiles or [])
        elif action == "connect":
            self.connect()
        if action != "stay":
            self.known = None     # the network changed: look again
            is_online, ssid, address = self.status(now)
        self.watch_router(now, is_online, ssid)
        self.publish(is_online, ssid, address)
        return action, is_online, ssid, address, profiles

    def status(self, now):
        fresh = self.known if self.known and now - self.known_at < NAME_SECONDS else None
        result = online(fresh)
        if result[0] and (result[1], result[2]) != fresh:
            self.known, self.known_at = (result[1], result[2]), now
        elif not result[0]:
            self.known = None
        return result


def main():
    keeper = Keeper()
    if "--check" in sys.argv:
        action, is_online, ssid, address, profiles = keeper.tick(act=False)
        route = wifi_router()
        print(json.dumps({"online": is_online, "ssid": ssid, "address": address, "saved": profiles,
                          "router": route and route[0], "router_answers": answers(*route) if route else None,
                          "default_route": default_route(), "would": action,
                          "note": "stay means leave the network alone"}, indent=2))
        return
    if os.geteuid() != 0:
        sys.exit("run as root")
    keeper.notice = count_quick_boot()
    # Leftovers from a crash or power cut: never start with the setup network up.
    if any(name == HOTSPOT for _, name, _ in active() or []):
        keeper.close_setup()
    while True:
        try:
            keeper.tick()
        except Exception as exc:   # keep watching whatever happens
            print(f"network keeper: {type(exc).__name__}: {exc}", flush=True)
        time.sleep(TICK)


if __name__ == "__main__":
    main()
