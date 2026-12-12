"""The ``ultra-instinct`` command (ADR-001, decision 1).

A skeleton: ``run`` and ``doctor`` exist so that later issues have somewhere to put their
work, and until then each says it is not implemented and exits non-zero.
"""

import argparse
import sys
from collections.abc import Sequence

from ultra_instinct import __version__

NOT_IMPLEMENTED = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ultra-instinct",
        description="An always-on AI agent for one owner. First release: a daily briefing.",
    )
    parser.add_argument("--version", action="version", version=f"ultra-instinct {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)
    commands.add_parser("run", help="produce the briefing for one cadence (not implemented yet)")
    commands.add_parser("doctor", help="check the host and configuration (not implemented yet)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    sys.stderr.write(f"ultra-instinct {args.command}: not implemented yet\n")
    return NOT_IMPLEMENTED


if __name__ == "__main__":
    sys.exit(main())
