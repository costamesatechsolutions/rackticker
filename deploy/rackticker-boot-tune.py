#!/usr/bin/env python3
"""Shrink the graphics memory reservation on a small headless Raspberry Pi.

    rackticker-boot-tune.py [--check] [--boot-dir DIR] [--status FILE]

Raspberry Pi OS boots with ``dtoverlay=vc4-kms-v3d``, which on a 512 MB board
reserves 256 MB of contiguous memory (CMA) for graphics. A RackTicker drives its
panel from the GPIO pins, not the GPU, so on a Pi 3A+ or Zero 2 W with no monitor
attached that reservation crowds the display, its plugins and the ADS-B feeders
into what is left, and they swap. ``cma-64`` (a documented parameter of the same
overlay) keeps 64 MB, enough for the console and an occasional monitor.

The change is made only when every one of these holds; otherwise nothing is touched:
  * the board is a Raspberry Pi with about 512 MB (larger Pis have room to spare),
  * no monitor is connected and the Pi does not boot to a desktop,
  * the owner has not opted out (/etc/rackticker/keep-graphics-memory),
  * config.txt enables vc4-kms-v3d exactly once for every board ([all] or no section),
  * nobody has set a CMA size anywhere (config.txt or cmdline.txt): theirs wins,
  * the installed overlay documents cma-64.

Before writing, config.txt is copied to /var/lib/rackticker-support/. Running it again
changes nothing. The new size takes effect at the next boot: until then the status
file says a restart is needed, and the web page shows it. Run as root; ``--check``
only reports. It never fails an install: problems are reported and it exits 0.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sys

TARGET = "cma-64"
TARGET_KB = 64 * 1024
# A 512 MB Pi reports about 425 MB of MemTotal (the GPU's share is excluded); a 1 GB
# Pi reports over 900 MB. Anything above this has the room and is left alone.
SMALL_PI_KB = 640 * 1024
OPT_OUT = Path("/etc/rackticker/keep-graphics-memory")
BACKUPS = Path("/var/lib/rackticker-support")
STATUS = Path("/var/lib/rackticker/reboot-required.json")
COMMENT = ("# RackTicker: 64 MB graphics memory on this headless 512 MB Pi "
           "(was the 256 MB default; a backup is in /var/lib/rackticker-support).")
OVERLAY = re.compile(r"^\s*dtoverlay\s*=\s*vc4-kms-v3d\s*(?:,(?P<params>[^#]*?))?\s*(?:#.*)?$")


@dataclass
class Facts:
    model: str = ""
    mem_total_kb: int = 0
    cma_total_kb: int | None = None   # what the running kernel reserved
    monitor: bool = False             # a display is connected right now
    desktop: bool = False             # boots to a graphical login
    opted_out: bool = False
    overlay_documents_target: bool = True
    cmdline: str = ""


@dataclass
class Plan:
    action: str            # "change", "tuned", "skip"
    reason: str
    text: str | None = None


def _sections(lines):
    """Yield (line, applies_to_every_board) for each config.txt line."""
    every = True
    for line in lines:
        header = re.match(r"^\s*\[([^\]]*)\]", line)
        if header:
            every = header.group(1).strip().lower() == "all"
        yield line, every


def plan(config: str, facts: Facts) -> Plan:
    if not facts.model.startswith("Raspberry Pi"):
        return Plan("skip", f"not a Raspberry Pi ({facts.model or 'unknown board'})")
    if facts.mem_total_kb <= 0 or facts.mem_total_kb > SMALL_PI_KB:
        return Plan("skip", f"this Pi has {facts.mem_total_kb // 1024} MB; only 512 MB boards need it")
    if facts.opted_out:
        return Plan("skip", f"the owner opted out ({OPT_OUT})")
    if re.search(r"(^|\s)cma=", facts.cmdline):
        return Plan("skip", "cmdline.txt sets its own cma= size; leaving it")

    lines = config.splitlines(keepends=True)
    matches = []
    for index, (line, every) in enumerate(_sections(lines)):
        code = line.split("#", 1)[0]
        found = OVERLAY.match(line)
        if found and every:
            matches.append((index, found))
        elif "cma" in code.lower():
            return Plan("skip", f"config.txt already sets a graphics memory size: {line.strip()}")
    if not matches:
        return Plan("skip", "config.txt does not enable vc4-kms-v3d for every board; nothing to shrink")
    if len(matches) > 1:
        return Plan("skip", "config.txt enables vc4-kms-v3d more than once; leaving it to the owner")

    index, found = matches[0]
    params = [p.strip() for p in (found.group("params") or "").split(",") if p.strip()]
    sizes = [p for p in params if p.lower().startswith("cma")]
    if sizes == [TARGET]:
        return Plan("tuned", "graphics memory is already 64 MB in config.txt")
    if sizes:
        return Plan("skip", f"config.txt chose its own graphics memory ({', '.join(sizes)}); leaving it")
    if facts.monitor:
        return Plan("skip", "a monitor is connected; it may need the larger graphics reservation")
    if facts.desktop:
        return Plan("skip", "this Pi boots to a desktop; it keeps its graphics memory")
    if not facts.overlay_documents_target:
        return Plan("skip", "the installed vc4-kms-v3d overlay does not document cma-64")

    newline = "\r\n" if lines[index].endswith("\r\n") else "\n"
    indent = re.match(r"^\s*", lines[index]).group(0)
    tail = re.search(r"\s*#.*$", lines[index].rstrip("\r\n"))
    replacement = f"{indent}dtoverlay=vc4-kms-v3d,{','.join(params + [TARGET])}"
    replacement += (tail.group(0) if tail else "") + newline
    new = lines[:index] + [COMMENT + newline, replacement] + lines[index + 1:]
    return Plan("change", "graphics memory 256 MB -> 64 MB (headless 512 MB Pi)", "".join(new))


def needs_reboot(config_action: str, facts: Facts) -> bool:
    """config.txt asks for 64 MB, but the running kernel reserved something else."""
    return config_action in ("change", "tuned") and facts.cma_total_kb not in (None, TARGET_KB)


# --- reading the real device ---------------------------------------------------------

def _read(path, default=""):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return default


def _meminfo(key):
    found = re.search(rf"^{key}:\s+(\d+) kB", _read("/proc/meminfo"), re.M)
    return int(found.group(1)) if found else None


def gather(boot: Path) -> Facts:
    drm = Path("/sys/class/drm")
    monitor = any(_read(status).strip() == "connected" for status in drm.glob("card*-*/status"))
    target = os.path.realpath("/etc/systemd/system/default.target")
    desktop = target.endswith("graphical.target") or Path("/etc/X11/default-display-manager").exists()
    readme = _read(boot / "overlays" / "README")
    documented = (boot / "overlays" / "vc4-kms-v3d.dtbo").exists() and (not readme or TARGET in readme)
    return Facts(model=_read("/proc/device-tree/model").replace("\0", "").strip(),
                 mem_total_kb=_meminfo("MemTotal") or 0, cma_total_kb=_meminfo("CmaTotal"),
                 monitor=monitor, desktop=desktop, opted_out=OPT_OUT.exists(),
                 overlay_documents_target=documented, cmdline=_read(boot / "cmdline.txt"))


def boot_dir() -> Path:
    for candidate in (Path("/boot/firmware"), Path("/boot")):
        if (candidate / "config.txt").is_file():
            return candidate
    return Path("/boot/firmware")


def write_config(path: Path, text: str, backups: Path) -> Path:
    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = backups / f"config.txt.before-graphics-memory-{stamp}"
    shutil.copy2(path, backup)
    temporary = path.with_name(path.name + ".rackticker-new")
    with open(temporary, "w", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    try:   # the boot partition is FAT: make the rename itself durable before a power cut
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    except OSError:
        pass
    return backup


def write_status(status: Path, reboot: bool, reason: str):
    if not reboot:
        status.unlink(missing_ok=True)
        return
    if not status.parent.is_dir():
        return
    # The boot it applies to: after any restart the notice no longer holds.
    body = {"reason": reason, "since": int(datetime.datetime.now().timestamp()),
            "boot_id": _read("/proc/sys/kernel/random/boot_id").strip()}
    try:
        old = json.loads(status.read_text())
        if old.get("boot_id") == body["boot_id"]:
            body["since"] = old.get("since", body["since"])
    except (OSError, ValueError):
        pass
    temporary = status.with_name(status.name + ".tmp")
    temporary.write_text(json.dumps(body) + "\n")
    os.chmod(temporary, 0o644)
    try:   # the web page runs as the folder's owner and reads this
        stat = status.parent.stat()
        os.chown(temporary, stat.st_uid, stat.st_gid)
    except OSError:
        pass
    os.replace(temporary, status)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="report only; change nothing")
    parser.add_argument("--boot-dir", type=Path)
    parser.add_argument("--status", type=Path, default=STATUS)
    parser.add_argument("--backups", type=Path, default=BACKUPS)
    args = parser.parse_args(argv)
    say = lambda message: print(f"[graphics memory] {message}", flush=True)
    try:
        boot = args.boot_dir or boot_dir()
        config_path = boot / "config.txt"
        facts = gather(boot)
        result = plan(_read(config_path), facts)
        say(result.reason)
        if result.action == "change" and not args.check:
            backup = write_config(config_path, result.text, args.backups)
            say(f"updated {config_path}; the previous file is {backup}")
        reboot = needs_reboot(result.action, facts)
        if reboot:
            live = facts.cma_total_kb // 1024
            say(f"RESTART NEEDED: the Pi still has {live} MB reserved for graphics until it restarts "
                f"(sudo reboot, or unplug it and plug it back in)")
        if not args.check:
            write_status(args.status, reboot, "Restart the Pi to finish freeing graphics memory "
                         f"({(facts.cma_total_kb or 0) // 1024} MB now, 64 MB after a restart).")
    except Exception as exc:   # never take an install down with it
        say(f"left unchanged: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
