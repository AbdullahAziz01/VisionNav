#!/usr/bin/env python3
"""Announce VisionNav backend IP on the LAN so the phone can auto-discover it.

Runs alongside Docker. Phone sends UDP "VISIONNAV_DISCOVER" to port 41234;
beacon replies "VISIONNAV_READY http://<ip>:8000". Also broadcasts a short
heartbeat so discovery works even if the probe is missed.

Usage:
  python tools/visionnav_lan_beacon.py
  python tools/visionnav_lan_beacon.py --port 8000 --beacon-port 41234
"""

from __future__ import annotations

import argparse
import socket
import time
from datetime import datetime

DISCOVER = b"VISIONNAV_DISCOVER"
PREFIX = b"VISIONNAV_READY "


def _lan_ipv4() -> str:
    """Best-effort LAN IP (not 127.0.0.1)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    finally:
        sock.close()
    return ip


def _ready_payload(api_port: int) -> bytes:
    return PREFIX + f"http://{_lan_ipv4()}:{api_port}".encode("ascii")


def main() -> int:
    parser = argparse.ArgumentParser(description="VisionNav LAN discovery beacon")
    parser.add_argument("--port", type=int, default=8000, help="Backend HTTP port")
    parser.add_argument(
        "--beacon-port", type=int, default=41234, help="UDP discovery port"
    )
    parser.add_argument(
        "--heartbeat", type=float, default=5.0, help="Broadcast interval seconds"
    )
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    except OSError:
        pass
    sock.bind(("0.0.0.0", args.beacon_port))
    sock.settimeout(1.0)

    payload = _ready_payload(args.port)
    print(
        f"[{datetime.now():%H:%M:%S}] VisionNav beacon on UDP {args.beacon_port} "
        f"-> {payload.decode('ascii')}",
        flush=True,
    )
    last_beat = 0.0
    while True:
        now = time.time()
        if now - last_beat >= args.heartbeat:
            payload = _ready_payload(args.port)
            for target in ("255.255.255.255", "<broadcast>"):
                try:
                    sock.sendto(payload, (target, args.beacon_port))
                    break
                except OSError:
                    continue
            # Also subnet broadcast for the current LAN IP
            ip = _lan_ipv4()
            parts = ip.split(".")
            if len(parts) == 4:
                bcast = ".".join(parts[:3] + ["255"])
                try:
                    sock.sendto(payload, (bcast, args.beacon_port))
                except OSError:
                    pass
            last_beat = now
            print(
                f"[{datetime.now():%H:%M:%S}] heartbeat {payload.decode('ascii')}",
                flush=True,
            )

        try:
            data, addr = sock.recvfrom(256)
        except socket.timeout:
            continue
        except OSError as exc:
            print(f"recv error: {exc}", flush=True)
            time.sleep(1)
            continue

        text = data.strip()
        if text.startswith(DISCOVER) or text == DISCOVER:
            payload = _ready_payload(args.port)
            try:
                sock.sendto(payload, addr)
                print(
                    f"[{datetime.now():%H:%M:%S}] replied to {addr[0]} "
                    f"-> {payload.decode('ascii')}",
                    flush=True,
                )
            except OSError as exc:
                print(f"reply error: {exc}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
