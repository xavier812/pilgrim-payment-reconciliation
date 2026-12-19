"""Verify the November Track 02 fixture through a running deployment."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--replay", type=Path, help="Path to Pilgrim's webhook_emitter.py for a full replay")
    parser.add_argument("--expect-replayed", action="store_true",
                        help="Check that the recovered webhook evidence survives a restart without resending it")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    def fetch(path):
        with urlopen(base + path, timeout=25) as response:
            return response.read()

    if b"Cash tie-out" not in fetch("/") or b"loadReport" not in fetch("/assets/dashboard.js"):
        raise SystemExit("Dashboard HTML or JavaScript did not load.")
    expected_csv = (ROOT / "output" / "exceptions.csv").read_bytes()
    if fetch("/api/exceptions.csv") != expected_csv:
        raise SystemExit("Downloaded CSV differs from the committed challenge CSV.")
    sandbox = json.loads(fetch("/api/sandbox/authorize-net/payment"))
    if sandbox["provider"] != "authorize.net" or not sandbox["approved"] or not sandbox["captured"]:
        raise SystemExit("The configured Authorize.net sandbox transaction was not approved and captured.")
    print(f"Dashboard, CSV download and Authorize.net transaction {sandbox['transaction_id']} verified.", flush=True)

    if args.replay:
        secret = os.environ.get("PAYMENT_WEBHOOK_SECRET")
        if not secret:
            parser.error("Set PAYMENT_WEBHOOK_SECRET to the deployment's replay secret.")
        replay = subprocess.run(
            [sys.executable, str(args.replay), "--url", base + "/webhooks/payments", "--secret", secret],
            stdout=subprocess.PIPE, text=True, check=True,
        )
        print(replay.stdout.strip(), flush=True)
        result = re.search(r"Delivered (\d+) requests\. 2xx responses: (\d+)\. Non-2xx: (\d+)\."
                           r" Still failing after retries: (\d+)\.", replay.stdout)
        if not result:
            raise SystemExit("Could not read Pilgrim's replay summary.")
        delivered, accepted, initial_errors, pending = map(int, result.groups())
        if (delivered, accepted, pending) != (3740, 3739, 0) or initial_errors < 1:
            raise SystemExit("Replay did not return the expected 3,739 successes and one signature rejection.")
        if fetch("/api/exceptions.csv") != expected_csv:
            raise SystemExit("Replay changed the expected November exceptions CSV.")

    totals = json.loads(fetch("/api/report"))["totals"]
    if totals["received"] != 509183759 or totals["difference"] != 0:
        raise SystemExit("Bank-confirmed cash or cash tie-out does not match the supplied fixture.")
    if (args.replay or args.expect_replayed) and totals["fees_and_tax"] != 8583626:
        raise SystemExit("The report did not include the recovered Razorpay capture and fee evidence.")
    print("Bank-confirmed cash and zero tie-out residual verified.")


if __name__ == "__main__":
    main()
