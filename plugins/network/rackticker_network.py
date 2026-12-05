"""Network: how your internet and the things on your rack are doing, with no controller.

No UniFi, no router login, no root. Everything is measured from the panel itself:

- Internet: how long a connection to two well-known anycast addresses (Cloudflare and
  Google by default) takes to open, every ten seconds. That is the round trip a ping
  measures, without needing the raw sockets ping needs. From it come latency, jitter,
  loss and a 30-minute graph.
- Router: the default gateway, read from the routing table, asked the same way. A
  router that refuses the connection still answered, so it counts as up.
- DNS: a real query to the resolver this device uses, timed.
- Uptime: how long the internet has answered without a break, and the drops in the
  last day. When it goes down the screen takes over and says whether the router still
  answers (the problem is upstream, your provider) or not (your own network).
- Services: anything on your network with a port, like a NAS, Home Assistant or Plex,
  shown up or down with its response time.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import random
import struct
import time

from PIL import Image, ImageDraw

from rackticker import (Module, Plugin, Provider, Snapshot, Storyboard, draw_text, draw_tiny, text_width,
                         tiny_width)

WHITE, GREY, DIM = (236, 238, 236), (140, 146, 150), (60, 64, 70)
GREEN, AMBER, RED, CYAN = (80, 230, 120), (255, 176, 40), (255, 50, 35), (60, 200, 255)

HISTORY = 30 * 60              # seconds the graph covers
LOSS_WINDOW = 5 * 60           # loss is counted over the last five minutes
DOWN_AFTER = 2                 # failed checks in a row before the internet counts as down
PROBE_TIMEOUT = 2.0
DNS_EVERY, SERVICES_EVERY, SAVE_EVERY = 60, 30, 240      # the file is saved at once on a drop
GAP = 600                      # longer than this with no checks (the panel was off): start a new streak
STATE_FILE = "network-state.json"
MAX_SERVICES = 12
INTERNET_CARD, UPTIME_CARD, SERVICES_CARD = 7.0, 6.0, 6.0


# --- measuring -----------------------------------------------------------------------------

def parse_targets(text, default_port=443):
    """'1.1.1.1:443, dns.google' -> [(host, port)]."""
    found = []
    for part in str(text or "").split(","):
        part = part.strip()
        if not part:
            continue
        host, _, port = part.rpartition(":") if part.count(":") == 1 else (part, "", "")
        found.append((host or part, int(port) if port.isdigit() else default_port))
    return found


def parse_services(text):
    """'NAS=192.168.1.10:5000, Plex=plex.local:32400' -> [(name, host, port)]."""
    found = []
    for part in str(text or "").split(","):
        part = part.strip()
        if not part:
            continue
        name, _, address = part.partition("=") if "=" in part else ("", "", part)
        address = address.strip()
        host, _, port = address.rpartition(":")
        if not host or not port.isdigit() or not 0 < int(port) < 65536:
            raise ValueError(f"'{part}' needs a host and port, like NAS=192.168.1.10:5000")
        found.append((name.strip() or host, host, int(port)))
    return found


def default_gateway(path="/proc/net/route"):
    """The default route's gateway from the Linux routing table, or None."""
    try:
        lines = Path(path).read_text().splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) > 3 and fields[1] == "00000000" and int(fields[3], 16) & 2:
            raw = struct.pack("<I", int(fields[2], 16))
            return ".".join(str(byte) for byte in raw)
    return None


def system_resolver(path="/etc/resolv.conf"):
    try:
        for line in Path(path).read_text().splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[0] == "nameserver" and ":" not in fields[1]:
                return fields[1]
    except OSError:
        pass
    return None


async def tcp_time(host, port, timeout=PROBE_TIMEOUT, refused_is_up=False):
    """Milliseconds to open a connection, or None. With refused_is_up, a host that turns
    the connection away has still answered, so that counts too."""
    started = time.perf_counter()
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except ConnectionRefusedError:
        return round((time.perf_counter() - started) * 1000, 1) if refused_is_up else None
    except (OSError, asyncio.TimeoutError):
        return None
    spent = round((time.perf_counter() - started) * 1000, 1)
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), 1)
    except (OSError, asyncio.TimeoutError):
        pass
    return spent


def dns_query(name, ident):
    header = struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0)
    labels = b"".join(bytes([len(part)]) + part.encode() for part in name.split("."))
    return header + labels + b"\x00" + struct.pack(">HH", 1, 1)


async def dns_time(server, name="cloudflare.com", timeout=PROBE_TIMEOUT):
    """Milliseconds for the resolver to answer a query, or None."""
    loop = asyncio.get_running_loop()
    ident = random.randrange(65536)
    answered = loop.create_future()

    class Listener(asyncio.DatagramProtocol):
        def datagram_received(self, data, addr):
            if len(data) >= 2 and struct.unpack(">H", data[:2])[0] == ident and not answered.done():
                answered.set_result(True)

        def error_received(self, exc):
            if not answered.done():
                answered.set_result(False)

    transport = None
    started = time.perf_counter()
    try:
        transport, _ = await loop.create_datagram_endpoint(Listener, remote_addr=(server, 53))
        transport.sendto(dns_query(name, ident))
        ok = await asyncio.wait_for(answered, timeout)
        return round((time.perf_counter() - started) * 1000, 1) if ok else None
    except (OSError, asyncio.TimeoutError):
        return None
    finally:
        if transport is not None:
            transport.close()


def spark(samples, now, width=128, span=HISTORY):
    """The last half hour in `width` columns: worst latency per column, -1 for a
    failed check, None where nothing was measured."""
    columns = [None] * width
    for at, ms in samples:
        age = now - at
        if not 0 <= age < span:
            continue
        x = width - 1 - int(age / span * width)
        value = -1 if ms is None else ms
        old = columns[x]
        if old is None or value == -1 or (old != -1 and value > old):
            columns[x] = value
    return columns


def summarize(samples, now):
    recent = [ms for at, ms in samples if now - at < LOSS_WINDOW]
    good = [ms for ms in recent if ms is not None]
    loss = round(100 * (len(recent) - len(good)) / len(recent)) if recent else 0
    ordered = [ms for _, ms in samples if ms is not None][-20:]
    jitter = (round(sum(abs(a - b) for a, b in zip(ordered, ordered[1:])) / (len(ordered) - 1), 1)
              if len(ordered) > 2 else None)
    return loss, jitter


class Feed(Provider):
    def __init__(self, context):
        self.context = context
        self.samples, self.fails = [], 0
        self.state = None            # online, since, outages, watching, beat
        self.next_check = self.next_dns = self.next_services = 0.0
        self.saved_at = 0.0
        self.router = self.dns = None
        self.services = []
        self.last_ms = None

    # A small file in this plugin's own folder keeps the streak and the drops across restarts.
    def _load(self, now):
        try:
            state = json.loads((Path.home() / STATE_FILE).read_text())
            state["outages"] = [tuple(o) for o in state.get("outages", []) if now - o[1] < 7 * 86400]
            if now - float(state.get("beat", 0)) > GAP:
                state.update(online=True, since=now)        # the panel was off: no claim about the gap
            return state
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return {"online": True, "since": now, "outages": [], "watching": now, "beat": now}

    def _save(self):
        path = Path.home() / STATE_FILE
        try:
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps({**self.state, "outages": [list(o) for o in self.state["outages"]]}))
            os.replace(temporary, path)
        except OSError:
            pass

    async def _internet(self, settings):
        targets = parse_targets(settings["targets"]) or [("1.1.1.1", 443)]
        times = await asyncio.gather(*(tcp_time(host, port) for host, port in targets[:3]))
        answered = [ms for ms in times if ms is not None]
        return min(answered) if answered else None

    async def _router(self, settings):
        chosen = settings["router"].strip().lower()
        if chosen in ("off", "none"):
            return None
        address = default_gateway() if chosen in ("", "auto") else settings["router"].strip()
        if not address:
            return None
        for port in (80, 53, 443):
            ms = await tcp_time(address, port, timeout=1.5, refused_is_up=True)
            if ms is not None:
                return {"address": address, "ms": ms}
        return {"address": address, "ms": None}

    async def _dns(self, settings):
        chosen = settings["dns_server"].strip().lower()
        if chosen in ("off", "none"):
            return None
        server = system_resolver() if chosen in ("", "auto") else settings["dns_server"].strip()
        if not server:
            return None
        return {"server": server, "ms": await dns_time(server)}

    async def _services(self, settings):
        wanted = parse_services(settings["services"])[:MAX_SERVICES]
        times = await asyncio.gather(*(tcp_time(host, port) for _, host, port in wanted))
        return [{"name": name, "ms": ms} for (name, _, _), ms in zip(wanted, times)]

    async def fetch(self):
        settings = self.context.settings
        clock, now = time.monotonic(), time.time()
        if self.state is None:
            self.state = await asyncio.to_thread(self._load, now)
        jobs = {}
        if clock >= self.next_check:
            self.next_check = clock + max(5, float(settings["check_seconds"]))
            jobs["internet"] = self._internet(settings)
            jobs["router"] = self._router(settings)
        if clock >= self.next_dns:
            self.next_dns = clock + DNS_EVERY
            jobs["dns"] = self._dns(settings)
        if clock >= self.next_services and settings["services"].strip():
            self.next_services = clock + SERVICES_EVERY
            jobs["services"] = self._services(settings)
        if not settings["services"].strip():
            self.services = []
        if jobs:
            results = dict(zip(jobs, await asyncio.gather(*jobs.values())))
            if "router" in results:
                self.router = results["router"]
            if "dns" in results:
                self.dns = results["dns"]
            if "services" in results:
                self.services = results["services"]
            if "internet" in results:
                self._record(results["internet"], now, settings)
        if now - self.saved_at >= SAVE_EVERY:
            self.state["beat"], self.saved_at = now, now
            await asyncio.to_thread(self._save)
        state = self.state
        loss, jitter = summarize(self.samples, now)
        day = [o for o in state["outages"] if now - o[1] < 86400]
        return Snapshot({
            "ms": self.last_ms, "online": state["online"], "since": state["since"], "loss": loss, "jitter": jitter,
            "spark": spark(self.samples, now), "router": self.router, "dns": self.dns, "services": self.services,
            "drops_today": len(day), "last_outage": list(state["outages"][-1]) if state["outages"] else None,
            "checked": bool(self.samples),
        })

    def _record(self, ms, now, settings):
        self.samples = [s for s in self.samples if now - s[0] < HISTORY] + [(now, ms)]
        self.last_ms = ms
        state = self.state
        if ms is None:
            self.fails += 1
            if state["online"] and self.fails >= DOWN_AFTER:
                started = now - (self.fails - 1) * max(5, float(settings["check_seconds"]))
                state.update(online=False, since=started, beat=now)
                self.saved_at = 0.0                       # save the change now
                if settings["alert"]:
                    self.context.emit_event("network", 20)
            return
        self.fails = 0
        if not state["online"]:
            state["outages"] = (state["outages"] + [(state["since"], now)])[-200:]
            short = now - state["since"] < 30
            state.update(online=True, since=now, beat=now)
            self.saved_at = 0.0
            if settings["alert"] and not short:
                self.context.emit_event("network", 10)


# --- the screen ------------------------------------------------------------------------------

def span(seconds, exact=False):
    """3D 4H, 5H 12M, 42M, or with exact 2M 10S."""
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days}D {hours}H"
    if hours:
        return f"{hours}H {minutes}M"
    if exact or minutes == 0:
        return f"{minutes}M {secs}S" if minutes else f"{secs}S"
    return f"{minutes}M"


def clock_span(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def speed_color(ms):
    if ms is None:
        return RED
    return GREEN if ms < 40 else AMBER if ms < 100 else RED


def ms_text(ms):
    return "--" if ms is None else str(round(ms)) if ms >= 10 else f"{ms:.1f}".rstrip("0").rstrip(".")


def pages(services, per=3):
    return [services[i:i + per] for i in range(0, len(services), per)]


def fit_name(name, room):
    """The name in the mixed font if it fits, else the tiny font, else whole words that fit."""
    if text_width(name, 1, True) <= room:
        return name, True
    upper = name.upper()
    if tiny_width(upper) <= room:
        return upper, False
    words, kept = upper.split(), ""
    for word in words:
        trial = f"{kept} {word}".strip()
        if tiny_width(trial) > room:
            break
        kept = trial
    return (kept or upper[:max(1, room // 4)]), False


class Network(Module):
    name = "network"
    event_priority = 30

    def __init__(self):
        self.story = Storyboard()

    def refresh_interval(self, context):
        return 1 / context.config["display"]["fps"]

    def _data(self, context):
        snap = context.snapshots.get(self.name)
        return snap.data if snap and isinstance(snap.data, dict) and snap.data.get("checked") else None

    def available(self, context):
        return self._data(context) is not None

    def hold(self, context):
        data = self._data(context)
        return bool(data and data["online"]) and self.story.hold()

    def render(self, context):
        frame = Image.new("RGB", (128, 32))
        data = self._data(context)
        t, now = context.animation_time, context.now.timestamp()
        if data is None:
            draw_text(frame, "Checking network", 2, 12, GREY, mixed=True)
            return frame
        if not data["online"]:
            self._offline(frame, data, now, t)
            return frame
        listed = pages(data["services"] or [])

        def build(visit):
            return ([("internet", INTERNET_CARD), ("uptime", UPTIME_CARD)]
                    + [(("services", index), SERVICES_CARD) for index in range(len(listed))])

        self.story.sync(t, build, context.scene)
        card, local, _ = self.story.current(t, build) or ("internet", t, 0)
        if card == "internet":
            self._internet(frame, data, local)
        elif card == "uptime":
            self._uptime(frame, data, now)
        else:
            self._services(frame, listed[min(card[1], len(listed) - 1)] if listed else [], local)
        return frame

    @staticmethod
    def _side(frame, rows, x=84, top=7):
        """Little label/value pairs down the right: (label, value, colour)."""
        for index, (label, value, color) in enumerate(rows):
            y = top + index * 6
            draw_tiny(frame, label, x, y, GREY)
            draw_tiny(frame, value, 128 - tiny_width(value), y, color)

    def _internet(self, frame, data, local):
        ms = data["ms"]
        draw_tiny(frame, "INTERNET", 0, 0, GREY)
        word, color = ("SLOW", AMBER) if ms is not None and ms >= 100 else ("ONLINE", GREEN)
        if data["loss"] >= 10:
            word, color = ("LOSSY", AMBER)
        draw_tiny(frame, word, 128 - tiny_width(word), 0, color)
        number = ms_text(ms)
        draw_text(frame, number, 0, 7, speed_color(ms), scale=2, smooth=True)
        x = text_width(number, 2) + 3
        draw_tiny(frame, "MS", x, 8, speed_color(ms))
        if data["jitter"] is not None:
            draw_tiny(frame, f"J{ms_text(data['jitter'])}", x, 15, GREY)
        rows = []
        router, dns = data.get("router"), data.get("dns")
        if router:
            rows.append(("ROUTER", "DOWN" if router["ms"] is None else ms_text(router["ms"]), speed_color(router["ms"])))
        if dns:
            rows.append(("DNS", "FAIL" if dns["ms"] is None else ms_text(dns["ms"]), speed_color(dns["ms"])))
        rows.append(("LOSS", f"{data['loss']}%", GREEN if data["loss"] == 0 else AMBER if data["loss"] < 10 else RED))
        Network._side(frame, rows[:3], top=6 if len(rows) == 3 else 7)
        Network._graph(frame, data["spark"], local)

    @staticmethod
    def _graph(frame, columns, local):
        """The last half hour along the bottom, drawn in from the left."""
        draw = ImageDraw.Draw(frame)
        top, bottom = 24, 31
        values = sorted(v for v in columns if v is not None and v >= 0)
        ceiling = max(30.0, values[int(len(values) * .9)] if values else 30.0)
        shown = min(128, int(local / 1.0 * 128) + 1)
        for x in range(shown):
            value = columns[x]
            if value is None:
                continue
            if value < 0:
                draw.line((x, top, x, bottom), fill=RED)
                continue
            height = max(1, min(bottom - top + 1, round(value / ceiling * (bottom - top + 1))))
            draw.line((x, bottom - height + 1, x, bottom), fill=speed_color(value))

    @staticmethod
    def _uptime(frame, data, now):
        last = data.get("last_outage")
        recovered = data["since"] if last else None
        if recovered and now - recovered < 120:
            draw_tiny(frame, "BACK ONLINE", 0, 0, GREEN)
            draw_tiny(frame, "AFTER", tiny_width("BACK ONLINE") + 4, 0, GREY)
            big, color, note = span(last[1] - last[0], exact=True), AMBER, "OF NO INTERNET"
        else:
            draw_tiny(frame, "ONLINE FOR", 0, 0, GREEN)
            big, color, note = span(now - data["since"]), WHITE, None
        scale = 2 if text_width(big, 2) <= 80 else 1
        draw_text(frame, big, 0, 7 if scale == 2 else 10, color, scale=scale, smooth=scale == 2)
        drops = data["drops_today"]
        Network._side(frame, [("24H", f"{drops} DROP" + ("" if drops == 1 else "S"), GREEN if not drops else AMBER)],
                      top=7)
        if note:
            draw_tiny(frame, note, 0, 26, GREY)
        if last and not note:
            line = f"LAST DROP {span(now - last[1])} AGO, {span(last[1] - last[0], exact=True)}"
            if tiny_width(line) > 128:
                line = f"LAST DROP {span(now - last[1])} AGO"
            draw_tiny(frame, line, 0, 26, GREY)
        elif not last:
            draw_tiny(frame, "NO DROPS SEEN", 0, 26, GREY)

    @staticmethod
    def _services(frame, rows, local):
        draw = ImageDraw.Draw(frame)
        for index, service in enumerate(rows):
            if local < index * .15:
                continue
            y = 1 + index * 11
            up = service["ms"] is not None
            draw.rectangle((0, y + 1, 4, y + 5), fill=GREEN if up else RED)
            right = f"{ms_text(service['ms'])}MS" if up else "DOWN"
            draw_tiny(frame, right, 128 - tiny_width(right), y + 1, GREY if up else RED)
            room = 128 - tiny_width(right) - 6 - 8
            name, mixed = fit_name(service["name"], room)
            if mixed:
                draw_text(frame, name, 8, y, WHITE if up else RED, mixed=True)
            else:
                draw_tiny(frame, name, 8, y + 1, WHITE if up else RED)

    @staticmethod
    def _offline(frame, data, now, t):
        blink = int(t * 2) % 2 == 0
        draw_tiny(frame, "INTERNET DOWN", 0, 0, RED if blink else (150, 30, 20))
        draw_text(frame, clock_span(now - data["since"]), 0, 7, RED, scale=2, smooth=True)
        router = data.get("router")
        if router and router["ms"] is not None:
            Network._side(frame, [("ROUTER", "OK", GREEN)], top=7)
            draw_tiny(frame, "ROUTER OK: YOUR ISP IS DOWN", 0, 26, AMBER)
        elif router:
            Network._side(frame, [("ROUTER", "DOWN", RED)], top=7)
            draw_tiny(frame, "ROUTER NOT ANSWERING: CHECK LAN", 0, 26, AMBER)
        else:
            draw_tiny(frame, "NO ANSWER FROM THE INTERNET", 0, 26, AMBER)


def validate_settings(settings):
    if not 5 <= float(settings.get("check_seconds", 10)) <= 60:
        raise ValueError("check_seconds must be 5 to 60")
    parse_services(settings.get("services", ""))
    if len(parse_services(settings.get("services", ""))) > MAX_SERVICES:
        raise ValueError(f"Up to {MAX_SERVICES} services")
    for host, port in parse_targets(settings.get("targets", "")):
        if not 0 < port < 65536:
            raise ValueError(f"Bad port for {host}")
    return settings


plugin = Plugin(
    "network", "Network", module=Network, provider=Feed, validate_settings=validate_settings,
    defaults={"services": "", "alert": True, "check_seconds": 10, "router": "auto", "dns_server": "auto",
              "targets": "1.1.1.1:443, 8.8.8.8:443"},
    help={"services": "Things on your network to watch, as Name=host:port, separated by commas. "
                      "Example: NAS=192.168.1.10:5000, Home Assistant=192.168.1.41:8123",
          "alert": "Take over the display when the internet goes down, and say when it is back",
          "router": "auto finds your router; or type its address; off to skip it",
          "dns_server": "auto uses the resolver this device uses; or type one; off to skip it",
          "targets": "Where the internet is timed: host:port, comma separated"},
    ui={"services": {"type": "tags", "label": "Services to watch"},
        "alert": {"label": "Take over when the internet drops"},
        "check_seconds": {"type": "slider", "min": 5, "max": 60, "step": 5, "unit": "s", "advanced": True,
                          "label": "Check every"},
        "router": {"advanced": True}, "dns_server": {"advanced": True, "label": "DNS server"},
        "targets": {"advanced": True, "label": "Internet test addresses"}},
)
