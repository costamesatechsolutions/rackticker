# RackTicker TikTok: "2 A.M. Rack Check"

Vertical 9:16, 1080×1920, 30 fps, 30 seconds. Files:

- `rackticker-tiktok.mp4`: the finished cut, with an original synthesised chiptune soundtrack
- `cover.png`: the cover frame
- `capture.py` and `build.py`: rebuild it from the real screens (see the end of this file)

**The idea.** We all stare at the blinking lights on our racks at 2 a.m. RackTicker gives
the rack something worth staring at. The punchline comes from the GitHub tagline:
*Rack enhancement that fits in 2U.*

**Look.** A flat cartoon with thick black outlines over a dark navy night. One homelabber
with heavy eyelids, the rack's LEDs reflected in their eyes. The rack is a 10U cabinet:
patch panel, switch, an empty 2U slot, two servers, a NAS and a UPS, with cable
spaghetti pouring over both sides. The panel shots are the real screens, captured from
the runtime at 128×32 and enlarged as round LED dots with a soft glow. The colours are
the panel's own: saturated red, amber, green, cyan and blue, with no pink or pastels.
Captions are heavy white text with a thick outline. Key words are yellow, or red for
the outage.

## Beat sheet

| Time | Picture | On-screen caption | Sound |
|---|---|---|---|
| 0.0–3.2 | Wide shot of the rack at night, LEDs blinking and cables everywhere. The homelabber stares up at it from the bottom of the frame. An LED bedside clock reads 2:07 AM. Slow push in. | **POV: it's 2 A.M.** / and you're staring at your rack again | Quiet, sneaky square-wave bass and a soft kick |
| 3.2–5.9 | Zoom into the servers and the switch, with the blinking speeding up. | **blink.** / **blink blink.** / **what does it MEAN** | A high blip on each "blink" |
| 5.9–8.4 | The face rises into frame, eyes darting left and right. | **Do you spend too much time looking at your rack?** | Bass holds, tension |
| 8.4–9.2 | The empty 2U slot flashes a dashed yellow outline marked "2U". | **Give it something to say.** | |
| 9.2–11.4 | The RackTicker panel slides in from the right and lands with a screen shake. Its message screen sparkles in: RACK MESSAGE / WILL FIT IN 2U. | **RackTicker** / (it will fit in 2U) | A clunk on the landing, then the full beat comes in: arpeggio and hats |
| 11.4–14.6 | Stock tape, up close. SLEEP ▼98.10% with a headline about checking the rack one more time. | **A live stock tape** / SLEEP is down 98%. Relatable. | Beat |
| 14.6–18.2 | Sportsbook: RACK league, NTP 1–2 DNS, live in the 3rd, line DNS −9.5. | **A Vegas sportsbook** / It's always DNS (−9.5) | Beat |
| 18.2–20.6 | Network screen: 11 ms, router 1.2, DNS 8, 0% loss, and the 30-minute graph drawing in. | **Your network at a glance** / Ping, router, DNS, uptime. No router login. | Beat |
| 20.6–24.2 | Outage takeover: INTERNET DOWN, a red counter running from 3:07, and ROUTER OK: YOUR ISP IS DOWN. The background flashes red, the panel shakes, the homelabber panics. | **And when the internet dies...** → **...it tells you who to blame.** / Win every "is it the Wi-Fi?" argument | Two-tone alarm beeps |
| 24.2–26.6 | Quick cuts, 0.8 s each: weather, a Cessna overhead, Pixel Town. | **Weather.** / **Planes overhead.** / **A tiny pixel town.** | Beat |
| 26.6–30.0 | End card: the rack with the panel installed, which reads RACKTICKER / OPEN SOURCE. | **Keep staring.** / Now there's something to see. / **RackTicker** / Rack enhancement that fits in 2U. / Open source · Raspberry Pi · 128×32 LEDs / github.com/costamesatechsolutions/rackticker / By Pine Heights Ventures LLC dba Costa Mesa Tech Solutions | The beat resolves |

**Voiceover** (optional; the cut works silent with captions). Use a deadpan, late-night
infomercial voice:

> "It's 2 a.m. You're staring at your rack again. Blink. Blink blink.
> Do you spend too much time looking at your rack? Give it something to say.
> RackTicker. Stocks. Odds. Your network, and who to blame when it dies.
> Keep staring. Rack enhancement that fits in 2U."

**Sound direction.** The video ships with an original soundtrack that `build.py`
synthesises, so there is no licensed music in it. It is a 120 BPM square-wave chiptune in A
minor. It stays hushed and sneaky until the panel lands, then kicks into a bouncy
arpeggio. If you swap in a TikTok library sound, pick something in the same spirit: lo-fi
chiptune or a deadpan elevator-funk loop that turns upbeat at 0:09. Use TikTok's
commercial sound library for a business account. Keep the clunk at 9.2 s and the alarm
at 20.6 s, because they carry the jokes.

## Captions and hashtags (pick one)

1. Do you spend too much time looking at your rack? Same. So we gave it something to say. 128×32 LEDs, open source, fits in 2U. #homelab #serverrack #raspberrypi #selfhosted #ledmatrix
2. It's always DNS, and now your rack shows the odds. RackTicker: stock tape, sportsbook, network and outage alerts, flights and a tiny pixel town on a 2U LED panel. #homelab #networking #sysadmin #raspberrypi #opensource
3. Rack enhancement that fits in 2U. Your blinking lights finally mean something. Free and open source, link in bio. #homelab #rackmount #ledsign #diytech #techtok

## Notes on what's real

- Every panel shot is the real RackTicker runtime and real bundled screens. Nothing on
  the LEDs is drawn by hand.
- The data is staged so the ad shows no real companies, teams, logos or locations:
  - the stock tape uses made-up symbols (SLEEP, RAM, COFFEE, CABLES)
  - the sports slate is a joke homelab league (DNS, NTP, PNG, ACK, CAT6, WIFI)
  - the plane is a private Cessna, not an airline
  - the Network screen gets a staged snapshot, so nobody had to unplug the internet
  - weather is live data for New York
- The message screen's text is "WILL FIT IN 2U", the same line the rack Pi shows.

## Rebuild

From the repository root:

```bash
python -m marketing.tiktok.capture /tmp/rackticker-frames
```

```bash
python -m marketing.tiktok.build /tmp/rackticker-frames marketing/tiktok
```

The first command writes the 128×32 frames for each clip. The second writes
`rackticker-tiktok.mp4`, `cover.png` and a scratch `soundtrack.wav`, which you can
delete. It needs Pillow, numpy and ffmpeg. Captions use Arial Black, which ships with
macOS; on Linux the build falls back to DejaVu Sans Bold.
