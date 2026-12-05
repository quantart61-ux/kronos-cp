"""kronos serve | verify-chain | ack"""
from __future__ import annotations
import argparse
import json
import sys
import urllib.request


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="kronos")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--config", default=".kronos/proxy_policy.toml")
    s.add_argument("--port", type=int, default=18080)
    f = sub.add_parser("forward", help="loopback forwarder; env KRONOS_FWD_TARGET and KRONOS_FWD_KEY")
    f.add_argument("--port", type=int, default=18081)
    f.add_argument("--passthrough-auth", action="store_true", help="keep the client's own Authorization/x-api-key (no KRONOS_FWD_KEY)")
    v = sub.add_parser("verify-chain")
    v.add_argument("path")
    a = sub.add_parser("ack")
    a.add_argument("--hash", required=True, help="trip_event_hash from /kronos/health")
    a.add_argument("--reason", required=True, help="at least 12 characters")
    a.add_argument("--port", type=int, default=18080)
    args = p.parse_args(argv)

    if args.cmd == "verify-chain":
        from . import ledger
        ok, msg, seq = ledger.verify(args.path)
        if ok:
            print(f"OK {msg}")
            return 0
        print(f"505 ERR_AUDIT_CHAIN_CORRUPTED first bad seq_id={seq}: {msg}")
        return 1
    if args.cmd == "forward":
        from .forwarder import serve
        serve(args.port, args.passthrough_auth)
        return 0
    if args.cmd == "ack":
        req = urllib.request.Request(f"http://127.0.0.1:{args.port}/kronos/ack", method="POST",
                                     data=json.dumps({"trip_event_hash": args.hash, "reason": args.reason}).encode(),
                                     headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                print(r.read().decode())
                return 0
        except urllib.error.HTTPError as e:
            print(e.code, e.read().decode())
            return 1
    from .proxy import load_config, serve
    serve(load_config(args.config), args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
