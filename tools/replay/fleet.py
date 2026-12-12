"""Local v2 entry point: pilot fleet {example,validate,replay,report}."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import economic
import fleet_cost
import fleet_example
import fleet_report
import report
import road
from inputs import HERE, check, load

ENGINE = dict(version='replay-v2', revision=economic.REVISION, economics_sha256=economic.PIN,
              shared_road_sha256=road.PIN, seed_rule='seed + 104729 * zero-based batch within day',
              source_sha256={name: hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in (
                  'cli.py','economic.py','fleet.py','fleet_cost.py','fleet_example.py','fleet_report.py',
                  'inputs.py','ledger.py','report.py','road.py','simulation.py','terms.py')})


def run(folder, output, decisions=None):
    check(not output.exists(), 'output', 'choose a fresh directory')
    cfg, days, hashes = load(folder, fleet=True)
    evidence = [fleet_cost.baseline(d) for d in days]
    notice = report.BANNER if cfg['synthetic'] else 'Private replay — modeled, not realized savings.'
    record = dict(notice=notice, engine=ENGINE, inputs=hashes, days={})
    binaries = saved = None
    if decisions is not None:
        check(decisions.is_file() and decisions.stat().st_size <= 128_000_000, 'decisions', 'missing or too large')
        saved = json.loads(decisions.read_text(encoding='utf-8'))
        check(saved['inputs'] == hashes and saved['engine'] == ENGINE, 'decisions', 'input or engine mismatch')
    else:
        binaries = economic.build()
    results = []
    for d, facts in zip(days, evidence, strict=True):
        prior = saved['days'][d.day] if saved else None
        if saved:
            check(type(prior) is dict, 'decisions', 'missing day')
        item, record['days'][d.day] = fleet_cost.evaluate(d, facts, binaries, prior)
        results.append(item)
    if saved:
        check(record == saved, 'decisions', 'unexpected extra or missing records')
    # Keep decision traces compact even at the upper pilot limits. Never
    # publish a run whose saved decisions the offline reader would reject.
    raw = json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n'
    check(len(raw) <= 128_000_000, 'decisions', 'split pilot into smaller date ranges')
    data = dict(notice=notice, engine=ENGINE, config=cfg, hashes=hashes, days=results,
                decisions_sha256=hashlib.sha256(raw.encode()).hexdigest(), summary=fleet_cost.summarize(results))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp)/'memo'
        dest.mkdir()
        (dest/'decisions.json').write_text(raw, encoding='utf-8')
        (dest/'report.json').write_text(report.json_text(data), encoding='utf-8')
        fleet_report.export(data, dest)
        dest.rename(output)
    return data


def main(argv):
    parser = argparse.ArgumentParser(prog='pilot fleet', description='Staffed van decision memo · replay-v2 only')
    commands = parser.add_subparsers(dest='command', required=True)
    demo = commands.add_parser('example', help='generate and replay two synthetic weeks of committed orders')
    demo.add_argument('directory', nargs='?', type=Path)
    demo.add_argument('--optional', action='store_true', help='include explicit optional offers and prior declines')
    for name, help_text in [('validate','check terms and reconcile recorded evidence without Rust'),
                            ('replay','compare physical policies, fleet sizes and price scenarios'),
                            ('report','rebuild the decision memo from saved actions offline')]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument('input', type=Path)
        if name == 'report':
            sub.add_argument('decisions', type=Path)
        if name != 'validate':
            sub.add_argument('output', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'example':
        parent = HERE/'.local'
        parent.mkdir(exist_ok=True)
        base = args.directory or Path(tempfile.mkdtemp(prefix='fleet-', dir=parent))
        if args.directory:
            base.mkdir(parents=True, exist_ok=False)
        args.input, args.output = base/'input', base/'results'
        fleet_example.generate(args.input, args.optional)
    if args.command == 'validate':
        _, days, _ = load(args.input, fleet=True)
        issues = [issue for d in days for issue in fleet_cost.baseline(d)[2]]
        for issue in issues:
            print(issue, file=sys.stderr)
        print(f'{len(days)} days; {len(issues)} evidence exceptions. Dispatch eligibility checked during replay.')
        return int(bool(issues))
    data = run(args.input, args.output, getattr(args, 'decisions', None))
    print(data['notice'])
    print('Memo:', (args.output/'report.html').resolve())
    print(data['summary']['reason'] or 'Scheduled reserve: '+data['summary']['conditions']['scheduled'])
    return 0
