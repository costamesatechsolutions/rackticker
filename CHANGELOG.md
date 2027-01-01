# Changelog

All notable changes will be recorded here. RackTicker uses Semantic Versioning.

## Unreleased

## 1.11.5 - 2026-12-31

- Wi-Fi: RackTicker could stay "connected" for hours while nothing got through: your
  router still listed it, but it was unreachable and its feeds stopped until it was
  unplugged. It now checks every minute that the router answers. After three minutes
  of silence it rejoins the Wi-Fi, after five it restarts the Wi-Fi driver, and after
  ten it restarts itself (at most once every six hours). An internet outage never
  triggers this, nor does a router that is away while other devices still answer.
  Each step is logged: `journalctl -u rackticker-network`.

## 1.11.4 - 2026-12-15

- Wi-Fi: after a router restart RackTicker could sit on its "RackTicker-Setup" network
  for hours, even though your Wi-Fi was fine: each time it tried your Wi-Fi it joined, but
  gave up before the router handed it an address. It now waits for the address, and if
  none comes it restarts the Wi-Fi driver and tries again. If that keeps failing it
  restarts itself (at most once every six hours), which is what fixed it by hand.
- Wi-Fi setup: the setup network no longer switches off for its periodic retry while a
  phone is joined to it, so you are not thrown off mid-setup (it still retries within
  15 minutes). A network that took the password but gave no address is no longer
  forgotten.
- Wi-Fi setup now logs what it does (setup page opened, network asked for, retries and
  why they failed) to the system journal, so a stuck setup can be diagnosed later.

## 1.11.3 - 2026-12-05

- Plugins: switching a plugin on when it is already on (a double tap, or a second request
  right after installing it) no longer unloads it. It used to stay running with no screen
  and no settings box until it was switched off and on again.
- Plugins: "Update all" no longer switches a plugin back on that you had switched off.
  It installs the new version and leaves it off.
- Control page on a phone: tapping a text box no longer zooms the whole page in (which
  left the settings sheet stuck and unscrollable), and a quick double tap on a switch
  no longer zooms. Pinch zoom still works.
- Easier on the SD card: the system log is saved every 2 minutes instead of every 15
  seconds, the playlist turning over is no longer logged (run with --debug to see it),
  the memory pulse writes once every 10 minutes unless memory, swap or heat needs
  watching, the Wi-Fi guard stops logging "started/finished" every minute, and the
  Network screen saves its state every 4 minutes instead of every minute.

## 1.11.2 - 2026-12-05

- Sportsbook: the line on a live game shows again on hockey, football and baseball cards.
  The shots on goal, the down or the batter took the corner every time, so the spread
  never appeared there. They now take turns every four seconds, and the line waits
  its turn when it would not fit beside the whole clock.

## 1.11.1 - 2026-12-05

- Fix text smearing or jumping for a moment on a Raspberry Pi 4: the panel driver
  used the Pi 3's GPIO timing everywhere, which is too fast for a Pi 4's pins. It now
  picks the timing from the board (4 on a Pi 4, 400 or CM4, 2 on a Pi 3), and a
  `--led-slowdown-gpio` in `/etc/rackticker/matrix.conf` still wins. Devices rebuild
  the driver on this update by themselves.

## 1.11.0 - 2026-12-05

- New screen, Network: your internet and your rack at a glance, measured by the panel
  itself with no UniFi, router login or root. Latency, jitter and loss with a
  half-hour graph, how quickly your router and DNS answer, how long the internet has
  been up and today's drops, and any service with a port (a NAS, Home Assistant,
  Plex) shown up or down. When the internet drops it takes over with a running clock
  and says whether your router still answers (your provider is down) or not (your own
  network is), then how long it was out. Switch it on from the Plugins page.
- `python -m app.dev check` creates its `--out` folder, keeps asking a provider that
  is still warming up for up to 20 seconds (a live stream, a big download), and gives
  the Pi's real slowdown (6–30×) next to render times.
- The offline copy of the community catalog lists all 34 plugins with their kinds.

## 1.10.7 - 2026-12-03

- Fix installed screens that fetch nothing (games and animations such as Derby
  night, Algorithms, Casino, Arcade and Pocket baseball) never being shown. They
  only told the display they had something to show after a fetch, so they sat in
  the rotation, switched on, and were skipped every time. They now say so as soon
  as they start.
- One switch, one meaning: a screen's switch on the Plugins tab is now the same
  "Show on my sign" switch as on the Display tab, so a screen you took off the sign
  no longer still reads "on" under Plugins. Switching a screen back on from Plugins
  puts it back on the sign. Data sources keep their plain on/off switch.

## 1.10.6 - 2026-12-03

- Fix the plugin sheet on the control page: on screens with a lot of settings
  (Freeway traffic, Sportsbook board) the preview squashed to nothing and the
  description and "Show on my sign" switch slid on top of it, so the switch could
  not be tapped. The sheet now keeps every row its full height and scrolls.
- Show the "Settings" heading once on screens that also show a data plugin's
  settings, trim "Name:" off descriptions in the Plugins sheet, and drop the old
  "leave at 0" hint under the place picker (it has its own "Use home location").

## 1.10.5 - 2026-12-02

- Name the plugin behind a memory-hungry or slow parse in the log. A parsing job
  that grows the helper by 24 MB, or runs while it holds 100 MB, is logged with its
  plugin, function, time and sizes. Any job taking 4 s or more is logged too. If the
  helper reaches 120 MB, it logs the code it is running. This is how the Markets
  plugin's 24 MB Polymarket feed was found taking a 512 MB Pi's helper past 160 MB
  every refresh. That memory crunch preceded the day's watchdog resets, including
  the one where the Wi-Fi driver stalled. Markets 1.1.0 fixes the feed.

## 1.10.4 - 2026-12-02

- Stop installed plugins from fetching while their screen is out of the playlist.
  A switched-off Video player was still running yt-dlp (about 50 MB and 40 s of
  CPU) every minute on a 512 MB Pi. A plugin fetches again as soon as it is put
  back in the playlist or previewed from the control page.
- Shrink the graphics memory reservation from 256 MB to 64 MB on headless 512 MB
  Raspberry Pis, from the installer and updater
  (`deploy/rackticker-boot-tune.py`). It runs only on a Pi with about 512 MB, no
  monitor connected and no desktop; it skips any Pi whose owner has set a CMA size
  or created `/etc/rackticker/keep-graphics-memory`. `config.txt` is backed up to
  `/var/lib/rackticker-support/` first, and running it again changes nothing.
  The new size applies after the next restart. Until then the installer output
  and Settings → Software both say a restart is needed.
- Log a one-line memory, swap, load and temperature reading every 30 seconds
  (`journalctl -t rackticker-pulse`). When short of memory, the line also names
  the processes holding the most. Write the system log to the card every 15
  seconds instead of every five minutes, so the moments before a freeze and
  watchdog reset are kept.

## 1.10.3 - 2026-12-01

- Run installed plugins' `offload()` parsing in a separate interpreter, including
  plugins loaded from entry files in a shared sandbox. Large JSON feeds can no
  longer hold that sandbox's interpreter lock and make unrelated screens appear
  hung. Recycled parsing helpers warm the installed entry files before taking over.
  Helpers also return freed parsing heap to the system after each installed-plugin job.
- Keep spawned Windows helpers' native standard handles off the sandbox frame
  and command pipes so parsing workers can start and answer normally.
- Sample plugin-process memory outside the display loop and reuse the result
  across screens sharing a process, rather than rereading `/proc` for every
  plugin in each status update.

## 1.10.2 - 2026-11-23

- Keep the display off after a restart when it was switched off in Home
  Assistant or the control page. Save power changes with the configuration,
  restore the last setting on startup, and apply it before lighting the panel.
  This fixes power-state loss; it does not repair SD-card errors or Wi-Fi hangs.

## 1.10.1 - 2026-10-31

- Recover from a Broadcom Wi-Fi driver stuck in an SDIO wait while the display is
  still running. An independent check saves the blocked stacks and requests a
  reboot after three minutes, limited to once per fifteen minutes. Ordinary
  network or internet outages do not trigger it.
- Bound reboot shutdown to two minutes when blocked kernel tasks prevent services
  from stopping. Keep diagnostics for the last twelve Wi-Fi incidents, including
  hangs detected during the reboot cooldown.
- Include the bundled plugins' animated previews in releases so the plugin store
  can display them on a fresh installation.
- Show GitHub's rate-limit reset time correctly on Windows.

## 1.10.0 - 2026-10-12

- **Screens are grouped:** Clocks, Around you, Sports, News and money, Space, Games, Ambient
  and art, This rack. Each group switches all on or all off in one tap, so 40 screens are as
  easy to manage as 8.
- **The store shows every plugin playing** before you install it: its own animation, straight
  from GitHub to your browser (nothing extra for the panel to download). Grouped the same way.
- A plugin's settings open with its animation at the top.
- Plugins can say where they belong with `"category"` in plugin.json (see docs/plugins.md).

## 1.9.0 - 2026-10-12

- **A simpler control page.** Three tabs instead of four, along the bottom on a phone so none
  is hidden off the edge. Display is the live panel plus one list of every screen with an
  on/off switch that saves by itself: no playlist to build. Tap a screen, or the settings
  button under the panel for whatever is showing, for its settings. Order and seconds are
  still there behind "Change order and timing", and are only minimums anyway: a screen
  finishes what it is showing first.
- **Plugin updates show up by themselves.** A number on the Plugins tab and an "Update all"
  button, instead of opening each plugin. The device asks GitHub at most every half hour.
- Plugins are a compact list, each with its own settings sheet; Settings keeps location,
  brightness and software up front and folds the rest away. The page no longer scrolls
  sideways on a phone.
- **Updating plugins no longer runs into GitHub's limit.** GitHub answers a home network 60
  times an hour, and each plugin update used to ask it two or three times, so "Update all"
  stopped after the first one or two with "rate limit exceeded". Now one look at a repository
  covers every plugin from it, and a plugin downloads just its own files (checked against
  GitHub's fingerprint of each) instead of the whole community repository, which had grown
  past 18 MB. If GitHub does say no, the page says so in words and when to try again.
- Turn on as many screens as you have: the playlist held at most 32.

## 1.8.2 - 2026-10-11

- **RackTicker no longer falls off Wi-Fi a few minutes after starting.** The Pi's Wi-Fi power
  saving let the chip stop answering and never recover: the panel kept scrolling saved
  headlines marked CACHED, or sat on its last frame, until it was unplugged. It is now off.
- The system log now really is kept across reboots (1.8.1 kept writing it to memory until the
  next start).

## 1.8.1 - 2026-10-11

- **A locked-up Pi now restarts itself instead of freezing the panel.** The display checks in
  with the system every few seconds; if it goes quiet for two minutes it is restarted. And the
  Pi's hardware watchdog is now on: if the whole Pi hangs, the board resets itself within
  seconds, where before it sat on its last frame until someone unplugged it. A kernel panic
  reboots after 10 seconds.
- **The system log now survives a reboot,** so the cause of a hang can be found afterwards.

## 1.8.0 - 2026-10-06

- **A forgotten Pause or "Show this screen" no longer freezes the panel.** After 30 minutes
  with nobody asking again, the playlist takes back over. A plane passing no longer takes over a
  paused screen, and an alert that starts while paused still counts down and ends. (The rack sat
  on one plane's card all night after a preview and a pause were left on.)
- **No more "landing in San Francisco" over Los Angeles.** A route on file is now checked
  against what the plane is doing: one low, descending and lined up on a nearby airport must be
  landing there, one climbing out must have left from close by, and one between airports must be
  heading toward its destination. If the route doesn't match, the card says where the plane is
  landing or leaving from instead.
- Error lines from community plugins now say which plugin they came from.
- **"ADS-B flights" is now "Planes overhead"**, and says what it does: planes over you with no
  hardware, from free community feeds around your home location.
- **Use a receiver on another computer.** Paste its `aircraft.json` address (a PiAware, readsb,
  tar1090 or ultrafeeder box) into "Receiver on your network". A USB stick on the Pi itself is
  still found on its own, and the free feed still covers any gap.

## 1.7.0 - 2026-09-30

- **A tidy Plugins page.** Everything on the device is one A–Z list by name, each tagged Built
  in or Community, instead of separate piles sorted by internal id. "Get more" lists only the
  community plugins you do not have yet (it used to repeat every installed one at the top of
  the page), with the box for a GitHub link underneath.
- **Update installs the newest release, whatever the page showed.** The button sent the
  commit the page had cached, so a stale page asked for an older version and failed. The
  device now checks GitHub at the moment you press it and installs only if that is newer.

## 1.6.1 - 2026-09-30

- **The Software page no longer offers an older version as an update.** A RackTicker running
  ahead of the newest release (deployed straight from main) was told an update was available,
  and installing it failed with "not newer than the one installed". The page now asks GitHub
  whether the release really comes after the installed version.

## 1.6.0 - 2026-09-30

- **Sports alerts wait for the TV.** Live feeds run ahead of broadcast, so a goal could
  appear on the panel before it happened on screen. Scores, banners and celebrations are now
  held back together by a broadcast delay: 30 seconds by default, set with "Alert delay
  (match your TV)" in the sports settings.
- **Headlines you can actually read.** The news desk crawled every headline past in 2×
  letters at 30 px/s: ten letters on the panel at a time, two and a half a second, half a
  minute a headline. The desk now shows the whole headline in 5×7 mixed case, two lines
  (about forty letters) at a time, rolling up a line once the eye has had time to take it
  in: a typical headline reads in eight seconds. It is the new `headline` style and what
  `auto` shows, with the Times Square zipper every third visit. The zipper and the TV lower
  third still crawl, but their 2× letters now step two LEDs at a time at twice the speed,
  which looks just as smooth and halves the wait.
- `wrap_text(text, width, scale, mixed)` is in the plugin API: whole-word lines that fit.
- **A feed that is down is not asked every five seconds.** Each failure doubles the wait
  before the next try, up to a minute, bundled and installed plugins alike, and saving new
  settings asks again straight away. On the test rack a price link was being refused by its
  server ("too many requests") every five seconds, all day.
- **No half-second freeze when a plane comes into range.** The ADS-B receiver's files, and
  the aircraft database a new arrival is looked up in, are parsed in the helper process
  instead of on a thread that held up the display; installing a plugin unpacks its
  download off the display's loop too.
- Sportsbook: a team without a logo gets dark letters on a light team colour; Boston's gold
  had white letters that could not be read.
- **News: BREAKING only when a story has just broken.** ESPN stamps its stories EST all
  year, so in summer each one looked an hour in the future and stayed BREAKING for an hour.
  With every feed down the desk now says so instead of passing off old stories as fresh.
- **No provider timeouts every 17 minutes.** When the parsing helper retired, flights, sports
  and news all timed out together until its replacement had started; the next helper is now
  ready before it takes over.
- **Lighter on the Pi.** The network keeper no longer runs three `nmcli` calls every ten
  seconds, and a Home Assistant broker that cannot be found is reported once, with the fix
  (use Home Assistant's IP address; `core-mosquito` only resolves inside Home Assistant).
- **Nothing cut off mid-read.** A plane passing overhead waits for a crawling headline to
  finish its lap, and installed plugins finish the card on show when their turn ends.
- **Sportsbook**: team logos fill the panel height and stay readable; baseball's bases,
  count and outs are spread across the card; a single run no longer takes over the panel.
- **Flights** with no route on file show type, height, speed and distance on whole lines.
- **Pixel Town / Rackville**: waves roll in from the horizon, people walk when they move,
  keep their feet on the ground and no longer clip through the taco truck, and the camera
  follows somebody.
- Weather: fog is a cloud with mist under it. The news ticker fills the panel to its last row.
- Restarting a plugin also stops the programs it started (an `ffmpeg` could outlive it).
- Run with Python older than 3.10, RackTicker says so up front instead of failing deep in an
  import; a laptop without an ADS-B receiver asks for a location instead of naming a file.
- Plugin docs: installed screens are drawn ahead, so `render()` must depend only on its
  context. `fx.dim` and `fx.plot` are cheaper.

## 1.5.0 - 2026-09-20

- **Smoother, and no more freezes.** The rack's own log showed the display stalling for up
  to two and a half seconds at a time. The Pi 3A+ was short of memory and had pushed the
  display's own pages out to the SD card; every stall was it waiting to read them back. The
  Pi now uses compressed swap in RAM (`rackticker-memory.service`, best effort and only if the
  kernel has zram), the processes hand freed memory back to the system, and each stall the
  panel suffers is recorded in `/api/state` with what it was doing: computing, waiting for
  swap, or collecting garbage.
- **Screens from installed plugins scroll smoothly.** They are drawn a few frames ahead of the
  one on show, so a late reply no longer shows as a hitch in a crawl, and the previous screen
  stays up until a plugin's first picture is ready instead of flashing black between screens.
- **One stuck plugin no longer restarts all of them.** A hung plugin used to be declared on a
  single unanswered request and took every other installed plugin down with it, blanking the
  screen being read. The process is now only stopped after real silence.
- **Screens are not snatched away mid-read.** A screen that says it has nothing to show gets
  four seconds to change its mind (a feed that blinks, a plugin restarting), a plane's card is
  finished before the playlist moves on, one failed refresh is no longer called "cached", and
  a passing plane waits twelve seconds into the current screen before it takes over.
- **The stock tape and the news desk stop stuttering when data arrives.** New quotes swap
  into the crawl without it jumping, and the news desk draws its headline strips a little at
  a time instead of all at once.
- **News says BREAKING** for a story under a minute old: a flashing red chip and its own
  bumper, instead of "0M AGO". Stories under fifteen minutes old glow amber.
- **Flights** are one still card: the airline, the city it left and the city it is going to
  in full (airport codes small beside them), a progress bar with the aircraft on it, and the
  time left. Nothing scrolls or turns over any more.
- The random-dot dissolve is no longer in the automatic rotation of transitions: on an LED
  panel it reads as flicker.

## 1.4.0 - 2026-09-20

- **Flights** now know what the aircraft is. A plane does not transmit its type, so
  the receiver never had one; RackTicker now reads the aircraft database that
  dump1090 keeps beside its own web page, the way its map does. Every aircraft
  overhead resolved instantly on the test rack, with no network call.
- **Sportsbook** keeps the line up once a game is under way: the favourite, the
  spread and the total alternate with the channel. Off with Lines on live games.
- **The stock tape** sits out the weekend; there is a setting for market hours only.
- The README says up front that anyone can write a screen, and links the starter.
  It also no longer claims the control page has no password.

## 1.3.0 - 2026-09-19

- **Pixel Town**: people no longer walk through the taco truck — they pass behind
  it — and hungry ones form a real queue at the window instead of standing inside
  one another, wait their turn and leave with the taco in hand. The street they
  walk down is new too: a pavement, shadows underfoot, lit shopfronts with their
  own awnings, a cook in the serving window, steam off the griddle, vans in the
  traffic, birds by day and a cat at 3 AM.
- The control page's port is now stated plainly: 8080 on a computer, 8081 on a Pi.

## 1.2.0 - 2026-09-19

- Reset goes as far back as you need, from Settings: settings and plugins, Wi-Fi
  only (for when RackTicker moves without you), everything, or **Ready to pass on**
  — which also clears the system log, the shell history and the device's own
  identity, then powers off.
- A device now makes its own machine id, ssh host keys and name on first boot after
  that reset, named after its Pi (`rackticker-3c4d`). Cards cloned from one image
  no longer share an identity, an ssh host key or a `.local` name.
- A welcome step on first open: pick where the rack is and RackTicker sets its
  location and its clock in one go.
- **Restart the display** in Settings, for the times a restart is all it needs.
- The Status screen now reports this device instead of placeholders: whether it is
  really online, its own temperature, and a failed update, which used to be visible
  only on the control page.
- Photographs of a built unit in the README.

## 1.1.0 - 2026-09-19

- Set the time zone from Settings, no SSH: clocks, schedules and news timestamps
  follow it anywhere in the world.

## 1.0.11 - 2026-09-19

- Update now always re-checks GitHub first, and a device refuses to install a
  version older than the one it runs. A cached answer could install an older release.

## 1.0.10 - 2026-09-19

- The parsing helper is recycled, so it no longer grows to a third of the memory in use.

## 1.0.9 - 2026-09-19

- An install is no longer mistaken for a crash: rolling back needs repeated restarts
  outside an install, and the display gets long enough to stop.

## 1.0.8 - 2026-09-19

- Memory and priority limits per service: the display, an update or a plugin can no
  longer take the machine (or ssh) down with them.

## 1.0.7 - 2026-09-19

- Installing no longer risks running a 512 MB Pi out of memory: the display pauses
  during the work, the panel companion compiles gently, and the Pi gets swap.
- Flights: the aircraft type shows beside the destination when both will not fit.

## 1.0.6 - 2026-09-19

- Flights: one still card with the airline, the big route, both cities in full and
  the time left. Nothing cycles.

## 1.0.5 - 2026-09-19

- Night brightness: near-black backgrounds and unlit TIX cells stay dark instead of glowing.
- Departures: announcements crawl one LED a frame under a steady heading.

## 1.0.4 - 2026-09-19

- The unplug-three-times password reset counts real power-ups only.

## 1.0.3 - 2026-09-19

- Forgot the password? Unplug RackTicker as soon as its panel lights up, three
  times in a row, and it is cleared. No computer needed.
- Dark colours no longer flicker in scan lines at low night brightness.

## 1.0.2 - 2026-09-19

- Optional control-page password (Settings → Software); stored only as a salted hash.
- Repeated crashes switch RackTicker back to the previous version by itself.
- The system log is capped so years of running do not wear out the SD card.

## 1.0.1 - 2026-09-19

- Updates from the web page with automatic rollback, daily self-healing, factory
  reset, Wi-Fi setup mode, a boot splash with the control page's address, and a
  one-line installer. Devices update to the newest published release.
- Hockey and football like the broadcast: shots, power plays, empty nets, goal
  scorers; a field strip with the first-down line, timeouts and big-play banners.
- News skips stories older than 12 hours (adjustable) and leads with the newest.
- Fixed: a blank panel after installing the network keeper, plugin installs
  from GitHub reading partial downloads.

## 1.0.0 - 2026-09

The first public release.

- Plugin platform: plugins are folders; install from a GitHub link or the
  community list, update and remove from the page; installed plugins run
  sandboxed in their own process. `python -m app.dev new/check/preview/push`
  and AGENTS.md guides for building screens with AI coding agents.
- New control page: Now / Screens / Plugins / Settings, team pickers, place
  search, one home location, light and dark.
- Home Assistant over MQTT discovery: light, screen picker, Show switches,
  Next and Message, ready for Alexa and Google through Home Assistant.
- Flights redesigned as an airport board with real airline marks, airport
  names, aircraft names and route progress; stale routes rejected.
- Traffic finds everything from your location: CHP incidents, Caltrans
  message signs and drive times drawn the way the signs read.
- Sportsbook: TV-style bases, count and outs; down and distance; big-play
  banners, and take-overs when your teams score or make the play.
- Lowercase with true descenders and accents for names and headlines.
- New: Data from a link, and community plugins Departures (with station
  announcements), Tanks, Quakes, Surf and Now playing (album art, lyrics and a
  car-stereo analyser).
- The printable 2U rack face, revision 10: four parts, eight screws.
- Smoothness: providers on their own thread, parsing off the render loop,
  steady panel refresh and colour-order tuning via matrix.conf.
