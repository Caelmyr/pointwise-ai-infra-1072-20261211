"""Use the vibration screening console from a terminal."""
import argparse
import json
import sys

from .console import COMMANDS, Desk, bench, demo, fuzz, listener
from .ledger import Book


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='var/rotorcue.db')
    parser.add_argument('--input', help='JSON file, otherwise read standard input')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=22080)
    parser.add_argument('--captures', type=int, default=193)
    parser.add_argument('--repeat', type=int, default=5)
    parser.add_argument('--rounds', type=int, default=32)
    parser.add_argument('--seed', type=int, default=1565)
    parser.add_argument('action', choices=(*COMMANDS, 'demo', 'bench', 'fuzz', 'serve'))
    args = parser.parse_args(argv)
    desk = Desk(Book(args.db))
    try:
        if args.action == 'serve':
            with listener(args.host, args.port, desk) as server:
                try:
                    server.serve_forever(poll_interval=.1)
                except KeyboardInterrupt:
                    pass
            return
        if args.action == 'demo':
            result = demo(desk)
        elif args.action == 'bench':
            result = bench(desk, args.captures, args.repeat)
        elif args.action == 'fuzz':
            result = fuzz(desk, args.rounds, args.seed)
        else:
            if args.input:
                with open(args.input, encoding='utf-8') as stream:
                    content = json.load(stream)
            else:
                content = json.load(sys.stdin)
            result = desk.act(args.action, content)
        print(json.dumps(result, sort_keys=True))
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(2, f'rotorcue: {exc}\n')


if __name__ == '__main__':
    main()
