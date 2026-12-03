# Pi reliability review — 2026-12-01

## Findings and changes

The replacement 32 GB card has not reproduced the old card's block-device / EXT4
read errors in the logs examined. Its root filesystem still occupied only about
7 GB. The partition table was backed up on the device, the root partition was
extended without moving its start, and the filesystem was grown online. Root now
reports 29 GB total and 24 GB available. This fixes capacity, not application stalls.

The 512 MB Pi shares one sandbox between 35 installed plugins. Large Markets JSON
parsing was running in a thread in that interpreter: sandbox startup did not enable
the parsing helper, and spawned helpers could not import installed entry-file
functions. Parsing could block unrelated screens; a restart was then attributed to
whichever screen happened to be awaiting a frame. RackTicker 1.10.3 enables the
helper in sandboxes, imports entry-file functions by path in the helper, and returns
freed parse heap to Linux after each call. Helper recycling remains enabled.

Status generation also read the same shared process's `/proc` memory file once per
plugin on the display loop. It now uses one cached measurement per process, sampled
by the watchdog off the display loop.

The headless Pi's graphics overlay reserved 256 MB of contiguous memory. The
installed overlay documentation supports `cma-64`; the device was changed to that
setting and rebooted after its boot configuration was backed up. This leaves more
ordinary memory for Python, avoiding competition with a large graphics allocation.
This is a device setting, not a global installer change. Backups of the partition
table and boot settings are under `/var/lib/rackticker-support/` on the Pi.

## Validation and limits

Before these changes, ordinary logs showed repeated multi-second stalls (including
11–18 seconds) and shared sandbox restarts. Stack sampling helped locate the work,
but the profiler itself caused substantial load; its timings are not a fair benchmark.

After deployment and the memory-setting reboot, an unprofiled 71-second exercise
previewed F1, Launches and Traffic while restarting the Markets provider. All 70
control requests answered: p95 40 ms, maximum 104 ms. No screens failed or sandboxes
restarted during the exercise. Normal playlist playback subsequently visited
Markets, F1, Departures, Quakes and ambient screens without another long stall over
more than 20 minutes of observation. One 1.8-second stall occurred during the first
minute after boot, and a later flight render took 308 ms. After a subsequent
application reinstall/restart, a 4.8-second startup stall was recorded while the
video decoder and initial feeds loaded. This is an improvement during normal
playback, not evidence that every startup hitch or a multi-day failure is eliminated.

All 272 core tests passed locally, including entry-file parsing in another PID,
helper recycling, shared and separate sandbox integration, and cached memory reads.
All 76 community repository tests passed. These do not guarantee external feed
availability or prove continuous multi-day operation.

## Plugin priorities

1. **Feed health visibility.** Sandbox status currently describes process health;
   provider errors are sent separately but not retained in the plugin status API.
   Show data age and a useful reason (login required, unreachable bridge, remote
   timeout) separately from process crashes. This would explain a moving panel
   with missing data without requiring SSH.
2. **Refresh scheduling.** Many providers start together. Stagger initial refreshes
   and measure parse queue time before changing the six-second provider deadline.
   Preserve previous good data when a feed misses its refresh.
3. **Bounded feeds.** Markets should continue returning only compact rows from its
   helper. Other large feeds should use the same public `offload()` path, bounded
   payloads/caches and sensible refresh intervals.
4. **Animation cost.** Observed render medians were F1 1.3 ms, Traffic 1.4 ms,
   Launches 1.5 ms, Quakes 2 ms, Markets 3.3 ms and Aquarium 6.6 ms. Tanks was the
   heaviest sampled installed renderer at 16.5 ms; profile its drawing before adding
   effects. These are device measurements for visited screens, not all-plugin maxima.
5. **Configuration dependencies.** Spotify needs its login; the iRacing bridge did
   not answer. Satellite and other remote feeds also logged timeouts. Keep these
   separate from runtime failures; do not disable them automatically just because
   an external service or the racing PC is temporarily unavailable.

The entire current community catalog is already installed. The device's update
check reported no available updates for the plugin repositories it checked.
More plugins are not
needed to address reliability. For variety without additional network dependencies,
use the existing Arcade, Retro Savers, Aquarium, Chess and Blocks screens. A curated
rotation of preferred live feeds plus a few offline screens is more useful than
adding more background fetchers before feed health and refresh scheduling improve.

## Follow-up — 2026-12-02

The Pi was reset by its hardware watchdog three times in one afternoon (`vcgencmd
get_rsts` = 0x20, a watchdog reset; no under-voltage flag; no kernel, SD-card or OOM
messages). Each reset followed growing multi-second display stalls with little CPU
time, and heavy swapping right after boot. That points to memory exhaustion, not
a crash in RackTicker. The largest avoidable load found was the Video player. Its
playlist entry was switched off, but its provider still ran yt-dlp every minute
while a YouTube resolve kept failing. 1.10.4 stops sandboxed providers whose screen
is out of the playlist. Video player 1.2.5 backs off failing sources up to 30 minutes.
The cause is not proven. The new `rackticker-pulse` log lines record memory
pressure up to the moment of any further reset.

Later the same evening `rackticker-pulse` caught the lead-up to two more resets.
Every 60–90 s, free memory fell to about 40 MB while the sandbox's parsing helper
grew to 150–217 MB for about 10 s. In one reset, the Wi-Fi SDIO driver timed out
(`mmc1: Timeout waiting for hardware interrupt`) during such a crunch, and the
Wi-Fi guard rebooted the Pi. The new helper log named the job: Markets parsing
Polymarket's events feed, which had grown to 24 MB (6,183 markets in 30 events).
Markets 1.1.0 asks for the 200 busiest markets instead (0.8 MB; 3 MB to parse, down
from 145 MB) and refuses feeds over 6 MB. Afterwards the helper peaked at 60 MB over
four minutes and swapping almost stopped. Longer observation is still needed.
