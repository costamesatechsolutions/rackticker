"""Capture native 128x32 panel frames for the TikTok promo, one folder per clip.

Run from the repository root:  python -m marketing.tiktok.capture OUT_DIR

Screens are the real modules and bundled plugins. Finance, sportsbook and weather use
live public data (weather is New York, so nothing reveals where it was made); the
flight is the built-in mock "united" scenario; the Network screen is fed a staged
snapshot so the outage take-over can be filmed without unplugging anything.
"""
import asyncio
import importlib.util
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from app.core.config import validate_config
from app.core.models import Game, Message, Snapshot, Team
from app.core.plugins import PluginRegistry
from app.core.runtime import Runtime
from app.outputs.browser import BrowserSink

ROOT = Path(__file__).resolve().parents[2]
FPS = 30
PLUGINS = {"finance": "plugins/finance/rackticker_finance.py",
           "sportsbook": "plugins/sportsbook/rackticker_sportsbook.py",
           "weather": "plugins/weather/rackticker_weather.py",
           "town": "plugins/pixel-town/rackticker_town.py"}
# A weekday late morning: the tape is live, the sun is up, the taco truck is open.
MOMENT = (2026, 9, 22, 11, 20)
# clip name -> (module, seconds)
CLIPS = {"message": ("message", 4.0), "finance": ("finance", 6.0), "sportsbook": ("sportsbook", 10.0),
         "weather": ("weather", 4.0), "flight": ("flight", 4.0), "town": ("town", 8.0),
         "message_end": ("message", 5.0)}
MESSAGES = {"message": Message("RACK MESSAGE", "WILL FIT IN 2U", False),
            "message_end": Message("RACKTICKER", "OPEN SOURCE", False)}


def staged_slate():
    """A homelab league: no real teams or logos in an ad, and DNS is always favoured."""
    def team(abbreviation, color, score=0):
        return Team(abbreviation, score, color)
    return [
        Game(team("DNS", "#ffd400", 2), team("NTP", "#00c8ff", 1), "live", "3RD 4:20", "RACK",
             extra={"home_spread": "-9.5", "away_spread": "+9.5"}),
        Game(team("ACK", "#ff8c1a"), team("PNG", "#1e90ff"), "pregame", "TONIGHT 2:00AM", "RACK",
             extra={"home_spread": "-3.5", "away_spread": "+3.5", "home_ml": "-180", "away_ml": "+150",
                    "total": "1.5", "home_record": "12-0", "away_record": "0-12"}),
        Game(team("CAT6", "#20d060", 7), team("WIFI", "#ff3b30", 0), "final", "FINAL", "RACK"),
    ]


def staged_tape():
    """The homelab market at 2 a.m. Made-up symbols, so no real company is in an ad."""
    def row(symbol, price, change, news=None, name=""):
        previous = price / (1 + change / 100)
        closes = [previous + (price - previous) * (i / 39) ** 1.6 + ((i * 7) % 5 - 2) * abs(price - previous) / 30
                  for i in range(40)]
        return {"symbol": symbol, "price": price, "previous": previous, "change": change, "delta": price - previous,
                "closes": closes, "category": "WATCH", "name": name,
                "news": {"title": news[0], "publisher": news[1], "hours": .2} if news else None}
    indices = [dict(row("LAB", 4096.0, 4.2), label="LAB"), dict(row("WATT", 612.0, 12.5), label="WATTS")]
    tape = [row("SLEEP", 0.42, -98.1, ("Owner checks the rack one more time", "2 AM WIRE")),
            row("RAM", 512.0, 212.4, ("Your 128 GB now worth more than the server", "HOMELAB DAILY")),
            row("COFFEE", 88.0, 38.6, None),
            row("CABLES", 3.1, -64.0, ("Velcro shortage blamed for spaghetti", "RACK REPORT"))]
    return {"indices": indices, "tape": tape}


def staged_flight():
    """A private plane with no airline, so no airline logo is in an ad."""
    from app.providers.mock_flights import normalize_flight
    return normalize_flight({"callsign": "N128RK", "aircraft": "C172", "origin": "LAS", "destination": "RNO",
                             "altitude_ft": 2400, "speed_kts": 108, "distance_miles": 0.6,
                             "bearing_deg": 300, "vertical_rate": 0})


def load(name, path):
    spec = importlib.util.spec_from_file_location(f"promo_{name}", ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def network_frames(out, seconds_up=4.0, seconds_down=5.0):
    net = load("network", "plugins/network/rackticker_network.py")
    start = datetime(*MOMENT).astimezone().timestamp()
    samples = [(start - (180 - i) * 10, 9.0 + (i * 7) % 6 + (14 if i % 37 == 0 else 0)) for i in range(180)]
    loss, jitter = net.summarize(samples, start)
    up = {"ms": 11.0, "online": True, "since": start - (12 * 86400 + 7 * 3600), "loss": loss, "jitter": jitter,
          "spark": net.spark(samples, start), "router": {"address": "192.168.1.1", "ms": 1.2},
          "dns": {"server": "192.168.1.1", "ms": 8.0}, "services": [], "drops_today": 0,
          "last_outage": None, "checked": True}
    down = dict(up, online=False, since=start - 187, ms=None)
    for clip, data, seconds in (("network", up, seconds_up), ("network_down", down, seconds_down)):
        screen = net.Network()
        folder = out / clip
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(int(seconds * FPS)):
            t = i / FPS
            context = SimpleNamespace(now=datetime.fromtimestamp(start + t).astimezone(), animation_time=t, scene=1,
                                      config={"display": {"fps": FPS},
                                              "plugins": {"network": dict(net.plugin.defaults)}},
                                      snapshots={"network": SimpleNamespace(data=data)})
            screen.render(context).save(folder / f"{i:04d}.png")


async def main():
    out = Path(sys.argv[1])
    registry = PluginRegistry()
    loaded = {name: load(name, path) for name, path in PLUGINS.items()}
    for module in loaded.values():
        registry.register(module.plugin)
    loaded["finance"].market_state = lambda now=None: "LIVE"    # filmed "during market hours"
    order = list(CLIPS.items())
    config = validate_config({
        "plugins": {"weather": {"latitude": 40.758, "longitude": -73.9855}, "town": {"real_data": False}},
        "modules": {name: {"enabled": True} for name in ("message", "flight")},
        "display": {"brightness": 100, "transition": "cut"},
        "playlist": [{"id": clip, "module": name, "duration": seconds, "enabled": True, "mode": "normal"}
                     for clip, (name, seconds) in order],
    }, registry)
    runtime = Runtime(config, BrowserSink(), registry)
    real_context = runtime.context
    shift = datetime(*MOMENT, tzinfo=real_context().now.tzinfo) - real_context().now
    runtime.context = lambda: replace(real_context(), now=real_context().now + shift)
    for _ in range(4):
        for name in runtime.providers:
            try:
                await runtime.refresh_provider(name)
            except Exception as exc:
                print(f"{name}: {exc}")
    games = staged_slate()
    runtime.snapshots["sports"] = Snapshot(games[0], source="staged", metadata={"slate": games})
    tape = staged_tape()
    runtime.snapshots["finance"] = Snapshot(tape, source="staged", metadata={"rotation_size": len(tape["tape"])})
    runtime.snapshots["flight"] = Snapshot(staged_flight(), source="staged")
    runtime.scheduler.tick(0, runtime.eligible())
    now, dt, done, counts = time.monotonic(), 1 / FPS, set(), {}
    for _ in range(int(FPS * (sum(s for _, s in CLIPS.values()) + 60))):
        now += dt
        if runtime.scheduler.current is not None and runtime.scheduler.current.id in MESSAGES:
            runtime.message = MESSAGES[runtime.scheduler.current.id]
        await runtime.step(dt, now)
        current = runtime.scheduler.current
        clip = current.id if hasattr(current, "id") else current.module
        if clip not in CLIPS:
            clip = next((c for c, (m, _) in order if m == current.module and c not in done), None)
        if clip is None or clip in done:
            if done >= set(CLIPS):
                break
            runtime.scheduler.next(runtime.eligible())
            continue
        camera = getattr(runtime.modules[current.module], "camera", None)
        if camera is not None:
            camera.dwell = 1e9
            if counts.get(clip) == 0:
                camera.look_at(165, urgent=True)
        folder = out / clip
        folder.mkdir(parents=True, exist_ok=True)
        index = counts.get(clip, 0)
        runtime.frame.save(folder / f"{index:04d}.png")
        counts[clip] = index + 1
        if counts[clip] >= CLIPS[clip][1] * FPS:   # frames, not the cursor: a screen can hold
            done.add(clip)
            print(f"{clip}: {counts[clip]} frames")
            runtime.scheduler.next(runtime.eligible())
    for event in runtime.events:
        if event["level"] != "info":
            print(event)
    await runtime.close()
    network_frames(out)
    print("network clips done")


if __name__ == "__main__":
    asyncio.run(main())
