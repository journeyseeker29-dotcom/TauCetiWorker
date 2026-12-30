#!/usr/bin/env python3
"""Measurement only, never part of a pull request: installed as <toolchain copy>/bin/lean, it runs the
real Lean and records wait4's ru_maxrss for this one compiler call, as docs/evidence/lean-peak-rss-*.json
does. /proc's VmHWM of the same process is recorded beside it as a check of the unit (both are KiB)."""

import json
import os
import sys
import time
from pathlib import Path

root = Path(sys.argv[0]).resolve().parent.parent
real = json.loads((root / ".measure-lean.json").read_text())["lean"]
args = sys.argv[1:]
if args == ["--print-prefix"]:
    print(root)
    sys.exit(0)
source = next((a for a in args if a.endswith(".lean")), None)
if source is None or "--server" in args:
    os.execv(real, [real, *args])


def meminfo():
    found = {}
    with open("/proc/meminfo") as lines:
        for line in lines:
            key, _, value = line.partition(":")
            if key in ("MemAvailable", "SwapFree"):
                found[key] = int(value.split()[0])
    return found


start = time.monotonic()
started = time.time()
child = os.fork()
if child == 0:
    os.execv(real, [real, *args])
hwm = swap = 0
low = meminfo()
while True:
    done, status, usage = os.wait4(child, os.WNOHANG)
    if done:
        break
    try:
        with open(f"/proc/{child}/status") as lines:
            for line in lines:
                if line.startswith("VmHWM:"):
                    hwm = max(hwm, int(line.split()[1]))
                elif line.startswith("VmSwap:"):
                    swap = max(swap, int(line.split()[1]))
        now = meminfo()
        low = {key: min(low[key], now[key]) for key in low}
    except (OSError, ValueError, IndexError, KeyError):
        pass
    time.sleep(0.2)
code = os.waitstatus_to_exitcode(status)
record = dict(
    source=source,
    started=round(started, 1),
    ended=round(time.time(), 1),
    argv=args,
    exit=code,
    seconds=time.monotonic() - start,
    ru_maxrss_kib=usage.ru_maxrss,
    proc_vmhwm_kib=hwm,
    proc_vmswap_peak_kib=swap,
    lowest_mem_available_kib=low.get("MemAvailable"),
    lowest_swap_free_kib=low.get("SwapFree"),
)
with open(os.environ["MEASURE_LEAN_LOG"], "a") as log:
    log.write(json.dumps(record) + "\n")
sys.exit(code if code >= 0 else 128 - code)
