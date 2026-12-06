"""One-shot maintenance commands for the ledger."""

import argparse
import sys

from trader.core.config import get_settings
from trader.core.db import session_scope
from trader.ledger import accounting


def main() -> int:
    """Run a ledger maintenance command."""
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    repair = subparsers.add_parser("repair-paper-timestamps")
    repair.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    if get_settings().mode != "paper":
        print("paper timestamp repair requires paper mode", file=sys.stderr)
        return 1
    with session_scope() as session:
        count = accounting.repair_paper_fill_timestamps(session, apply=args.apply)
    if args.apply:
        print(f"repaired and verified {count} paper fill timestamps")
    else:
        print(f"{count} paper fill timestamps need repair")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
