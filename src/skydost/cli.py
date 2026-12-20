from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="skydost")
    ap.add_argument("--gate", action="store_true", help="run the back-to-back release gate (simulated)")
    ap.add_argument("--export-log", action="store_true", help="export diagnostics and exit")
    ap.add_argument("--parse", metavar="TEXT", help="show how a command is understood")
    args = ap.parse_args(argv)
    if args.parse:
        from .lang import parse
        intent, toks = parse(args.parse)
        print(intent.as_dict(), toks)
        return 0
    if args.gate:
        from .selftest import run_gate
        return run_gate()
    if args.export_log:
        from .diag import Diag
        print(Diag().export())
        return 0
    from .ui import run
    return run()
