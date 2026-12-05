#!/usr/bin/env bash
# A line on how the Pi itself is doing, for the system log: every 30 seconds while memory
# is short or swap is busy, otherwise one every 10 minutes, so a healthy Pi is not writing
# to its SD card all day for nothing:
#
#   pulse: avail 183M, zram 136/207M, card swap 12M, swap in 4/s out 0/s, load 1.30, 55.8C
#
# When the Pi locks up, the hardware watchdog resets it and the panel goes dark for a
# minute. Afterwards `journalctl -b -1 -t rackticker-pulse | tail` says whether memory
# was running out, the SD card swap was thrashing, or it ran hot, right up to the end.
# Only shell builtins reading /proc: no process is started per sample.
set -u
interval="${1:-30}"

value() {   # value FILE KEY: the number after "KEY" in a /proc table
  local key rest
  while read -r key rest; do
    [[ "$key" == "$2" || "$key" == "$2:" ]] && { echo "${rest%% *}"; return; }
  done < "$1"
  echo 0
}

low_mb="${2:-90}"
quiet_every=20          # samples between lines while all is well (20 x 30 s = 10 minutes)
since_line=$quiet_every

biggest() {   # the three processes holding the most memory, "name 123M"
  local status key size name rss swap list=()
  for status in /proc/[0-9]*/status; do
    name= rss=0 swap=0
    while read -r key size _; do
      case "$key" in
        Name:) name="$size" ;;
        VmRSS:) rss="$size" ;;
        VmSwap:) swap="$size"; break ;;
      esac
    done 2>/dev/null < "$status"
    (( rss + swap > 8192 )) && list+=("$(( (rss + swap) / 1024 )) $name")
  done
  printf '%s\n' "${list[@]}" | sort -rn | head -3 | while read -r mb name; do printf '%s %sM ' "$name" "$mb"; done
}

last_in=$(value /proc/vmstat pswpin); last_out=$(value /proc/vmstat pswpout)
while :; do
  sleep "$interval"
  avail=$(( $(value /proc/meminfo MemAvailable) / 1024 ))
  zram=- card=0
  while read -r name type size used _; do
    [[ "$name" == /dev/zram* ]] && zram="$(( used / 1024 ))/$(( size / 1024 ))M"
    [[ "$type" == file ]] && card=$(( card + used / 1024 ))
  done < <(tail -n +2 /proc/swaps)
  now_in=$(value /proc/vmstat pswpin); now_out=$(value /proc/vmstat pswpout)
  rate_in=$(( (now_in - last_in) / interval )); rate_out=$(( (now_out - last_out) / interval ))
  last_in=$now_in; last_out=$now_out
  read -r load _ < /proc/loadavg
  temp=$(< /sys/class/thermal/thermal_zone0/temp) 2>/dev/null || temp=0
  line="pulse: avail ${avail}M, zram ${zram}, card swap ${card}M, swap in ${rate_in}/s out ${rate_out}/s,"
  line+=" load ${load}, $(( temp / 1000 )).$(( temp % 1000 / 100 ))C"
  # Short of memory: say who has it (resident + swapped), so a freeze names a suspect.
  (( avail < low_mb )) && line+=", biggest: $(biggest)"
  since_line=$(( since_line + 1 ))
  if (( avail < low_mb || rate_in > 100 || rate_out > 300 || temp > 75000 || since_line >= quiet_every )); then
    echo "$line"
    since_line=0
  fi
done
