#!/usr/bin/env python3
"""
SoftAP switch.

Turns off the Wi-Fi access point of a Pico while keeping it on the home network,
then reads the SoftAP state back. The SoftAP comes back when the device
reboots: run the script again after a reboot.

Usage:
    python3 soft_ap.py --ip 192.168.1.100 --pin 1234
    python3 soft_ap.py --ip 192.168.1.100 --pin 1234 --on
    python3 soft_ap.py --ip 192.168.1.100 --pin 1234 --status
    python3 soft_ap.py --ip 192.168.1.100 --pin 1234 --verbose
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import asyncio
import argparse
import logging

from open_pico_local_api import (
    NotSupportedError, PicoClient, PicoConnectionError, PicoDeviceError, PicoTimeoutError,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Turn the SoftAP of a Pico device off (or back on).")
    parser.add_argument("--ip",      required=True,       help="Device IP address on the home network")
    parser.add_argument("--pin",     required=True,       help="Device PIN")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--on",      action="store_true", help="Turn the SoftAP back on")
    action.add_argument("--status",  action="store_true", help="Only print whether the SoftAP is on")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose debug logging")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG, format="%(name)s %(levelname)s %(message)s")

    async with PicoClient(ip=args.ip, pin=args.pin, verbose=args.verbose) as device:
        print(f"SoftAP is {'on' if await device.get_soft_ap() else 'off'}.")
        if args.status:
            return

        try:
            await device.set_soft_ap(args.on)
            print(f"✅ Device accepted: SoftAP {'on' if args.on else 'off'}.")
        except PicoTimeoutError:
            print("⚠️ No reply: it can get lost while the device restarts its Wi-Fi.")

        await asyncio.sleep(10)  # let the device rejoin the network
        is_on = await device.get_soft_ap()
        print(f"{'✅' if is_on == args.on else '❌'} Device reachable, SoftAP is {'on' if is_on else 'off'}.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (NotSupportedError, PicoConnectionError, PicoDeviceError, PicoTimeoutError) as e:
        sys.exit(f"Error: {e}")
