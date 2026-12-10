import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys

from .desk.contracts import ACTIONS
from .desk.inputs import load_local_pair, load_path
from .desk.rehearsal import benchmark, demo
from .desk.service import Workbench
from .http import listen
from .wire.service import fuzz


def main(argv=None):
    options = argparse.ArgumentParser(description='Inspect and collect caption-source evidence')
    options.add_argument('--db', type=Path, default=os.environ.get('APP_DB', 'var/captions.sqlite3'))
    verbs = options.add_subparsers(dest='verb', required=True)
    for action, description in ACTIONS.items():
        command = verbs.add_parser(action, help=description)
        command.add_argument('case_sheet', type=Path)
    server = verbs.add_parser('serve', help='Run the local archive desk over HTTP')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', default=8080, type=int)
    verbs.add_parser('demo', help='Open the station interview sample case')
    perf = verbs.add_parser('bench', help='Measure raw intake and discrepancy creation')
    perf.add_argument('--size', type=int, default=120)
    perf.add_argument('--repeats', type=int, default=5)
    faults = verbs.add_parser('fuzz', help='Replay malformed and randomly split source streams')
    faults.add_argument('--seed', type=int, default=7)
    faults.add_argument('--rounds', type=int, default=40)
    args = options.parse_args(argv)
    try:
        if args.verb == 'bench':
            result = benchmark(args.size, args.repeats)
        elif args.verb == 'fuzz':
            result = fuzz(args.seed, args.rounds)
        else:
            workbench = Workbench(args.db)
            if args.verb == 'serve':
                listen(workbench, args.host, args.port)
                return 0
            if args.verb == 'demo':
                result = demo(workbench)
            else:
                load = load_local_pair if args.verb in ('permissions', 'prepare') else load_path
                result = getattr(workbench, args.verb)(load(args.case_sheet))
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f'{args.verb}: {error}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
