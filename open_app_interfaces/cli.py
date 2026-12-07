"""Unified `oai` CLI entrypoint for agent bash shells and benchmark verifiers."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from open_app_interfaces.broker import BrokerClient


def _parse_kv_or_json(params_json: str | None, kv_pairs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if params_json:
        loaded = json.loads(params_json)
        if not isinstance(loaded, dict):
            raise ValueError("--params must decode to a JSON object")
        out.update(loaded)
    for item in kv_pairs:
        if "=" not in item:
            raise ValueError(f"Expected key=value in --set, got: {item}")
        k, raw_v = item.split("=", 1)
        try:
            out[k] = json.loads(raw_v)
        except json.JSONDecodeError:
            out[k] = raw_v
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="oai",
        description="OpenAppInterfaces CLI: commercial-parity programmatic interfaces for Linux desktop software.",
    )
    ap.add_argument("--socket", default=None, help="Optional UNIX broker socket path (defaults to $OAI_BROKER_SOCK).")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    sub.add_parser("catalog", help="List all registered open-source app adapters, commercial counterparts, and operations.")
    sub.add_parser("ping", help="Check connectivity and execution UID of the active broker/runtime.")

    call_p = sub.add_parser("call", help="Invoke `<app_id> <operation>` with JSON parameters.")
    call_p.add_argument("app_id", help="Adapter identifier (e.g. office, freecad, kicad, blender, workstation).")
    call_p.add_argument("operation", help="Operation name exposed by the adapter.")
    call_p.add_argument("--params", default=None, help="JSON object string of operation arguments.")
    call_p.add_argument("--set", action="append", default=[], help="Individual key=value (JSON or string) overrides.")

    args = ap.parse_args(argv)
    client = BrokerClient(socket_path=args.socket)

    if args.subcmd == "ping":
        resp = client.request({"type": "ping"})
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        return 0 if resp.get("ok") else 1

    if args.subcmd == "catalog":
        resp = client.request({"type": "catalog"})
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        return 0 if resp.get("ok") else 1

    params = _parse_kv_or_json(args.params, args.set)
    resp = client.request({
        "type": "call",
        "app_id": args.app_id,
        "operation": args.operation,
        "params": params,
    })
    print(json.dumps(resp, indent=2, ensure_ascii=False))
    return 0 if resp.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
