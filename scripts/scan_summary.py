#!/usr/bin/env python3
"""Print a plain summary of one scanner ledger, for a terminal or a workflow step summary.

    python3 scripts/scan_summary.py out/footage-scan/record.json
"""
import json
import sys
from pathlib import Path


def summary(record):
    lines = ['query: %s' % record.get('query'),
             'source used: %s' % (record.get('source_used') or 'none'),
             'minimum short side: %s px' % record.get('min_short_side')]
    for name, st in (record.get('sources') or {}).items():
        lines.append('%-8s %s' % (name, json.dumps(st)))
    for c in record.get('clips', []):
        lines.append('kept %s  %s  %ss  %s  %s' % (c['id'], c.get('resolution'), c.get('duration_s'),
                                                   c['licence'], c.get('source_url')))
    for s in record.get('skipped', []):
        lines.append('skip %s %s - %s' % (s.get('provider'), s.get('id'), s.get('reason')))
    lines.append('posted: %s (%s)' % (record.get('posted'), record.get('posting')))
    return lines


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    path = Path(argv[0] if argv else 'out/footage-scan/record.json')
    if not path.exists():
        print('no record at %s' % path)
        return 1
    print('\n'.join(summary(json.loads(path.read_text()))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
