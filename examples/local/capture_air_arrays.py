#!/usr/bin/env python3
"""
Air arrays capture.

Polls a Pico device and appends every state packet to a JSON Lines file,
one record per poll: {"ts": <ISO time>, "packet": <raw state>}.
Prints fan_dir, par_amb and par_ext, plus the parsed room and supply values,
to follow the capture live.

Used to collect real par_amb / par_ext data (hass-open-tecnosystemi issue #31).

Usage:
    python3 capture_air_arrays.py --ip 192.168.1.100 --pin 1234
    python3 capture_air_arrays.py --ip 192.168.1.100 --pin 1234 --interval 5 --out capture.jsonl
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import asyncio
import argparse
import json
from datetime import datetime

from open_pico_local_api import PicoClient, PicoTimeoutError


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture par_amb / par_ext from a Pico device.")
    parser.add_argument("--ip",       required=True,          help="Device IP address")
    parser.add_argument("--pin",      required=True,          help="Device PIN")
    parser.add_argument("--interval", type=float, default=5,  help="Polling interval in seconds (default: 5)")
    parser.add_argument("--out",      default=None,           help="Output file (default: pico_air_<date>_<time>.jsonl)")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    out = args.out or f"pico_air_{datetime.now():%Y%m%d_%H%M%S}.jsonl"

    print(f"Capturing {args.ip} every {args.interval}s into {out}. Press Ctrl+C to stop.\n")

    async with PicoClient(ip=args.ip, pin=args.pin) as device:
        with open(out, "a", encoding="utf-8") as f:
            while True:
                now = datetime.now()
                try:
                    status = await device.get_status()
                except PicoTimeoutError:
                    print(f"[{now:%H:%M:%S}]  timeout")
                else:
                    packet = status.to_dict()
                    # The packet is meant to be shared: never write the PIN.
                    packet.pop("pin", None)
                    f.write(json.dumps({"ts": now.isoformat(timespec="seconds"), "packet": packet}) + "\n")
                    f.flush()

                    p = status.parameters
                    print(
                        f"[{now:%H:%M:%S}]  mode={status.operating.mode.name}  fan_dir={packet.get('fan_dir')}"
                        f"  par_amb={packet.get('par_amb')}  par_ext={packet.get('par_ext')}"
                        f"  room={p.room_temperature}°C/{p.room_humidity}%"
                        f"  supply={p.supply_temperature}°C/{p.supply_humidity}%"
                    )

                await asyncio.sleep(args.interval)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
