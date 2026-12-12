"""Local, single-depot historical dispatch review."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import example
import ledger
import report
import road
from inputs import HERE, Invalid, check, load
from simulation import State, simulate

ENGINE = dict(revision=road.REVISION, source_sha256=road.PIN, protocol='Wave 6A / policy + insertion',
              simulator='replay-v1', seed_rule='config.seed + 104729 * zero-based batch per day',
              replay_sha256={name: hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                             for name in ('cli.py', 'inputs.py', 'simulation.py', 'road.py', 'ledger.py', 'report.py')})


def validate(days):
    problems = []
    for d in days:
        State(d)
        facts, issues, coverage = ledger.observed(d)
        problems.extend(issues)
        if coverage['assignments'] == len(d.jobs):
            try:
                problems.extend(ledger.reconcile(d, facts, simulate(d, 'incumbent')))
            except Invalid as e:
                if not str(e).startswith('assignments.csv:'):
                    raise
                problems.append(str(e))
    return problems


def run(folder, output, decisions=None):
    check(not output.exists(), 'output', 'choose a new directory; no overwrites')
    cfg, days, hashes = load(folder)
    # Repricing is allowed, but not changing decision-time inputs or back-office evidence.
    fingerprint = dict(hashes)
    fingerprint['config.json'] = hashlib.sha256(report.json_text({k: v for k, v in cfg.items() if k != 'rates'}).encode()).hexdigest()
    for d in days:
        State(d)
    exe = saved = None
    engine = ENGINE
    if decisions is None:
        exe = road.build()
    else:
        check(decisions.is_file() and decisions.stat().st_size <= 32_000_000, 'decisions', 'missing or too large')
        saved = json.loads(decisions.read_text(encoding='utf-8'))
        # Preserve byte-identical reports from the original v1 release only.
        original = dict(ENGINE, replay_sha256=dict(ENGINE['replay_sha256'], **{
            'cli.py': '19c3050647301691310025f551ae41059c7be25faaccad65da9ab332490dc19b',
            'inputs.py': '9593208c605fab11449ed91495320c69a8210be2a73867f2c20be449d36b12ca',
            'simulation.py': '6b5c195d6019281d5bd1e4643b1d48c04e32a99ff4ae24bee27b97dd770f5045',
            'ledger.py': '618593d3f9a0feddef60a8c01be0ca17cbe01f9c1a0d502c3d3e077260dd2c6b',
        }))
        engine = saved['engine']
        check(saved['inputs'] == fingerprint and engine in (ENGINE, original) and
              set(saved['days']) == {d.day for d in days}, 'decisions', 'input, engine or day mismatch')
    evaluated = [ledger.evaluate(d, exe, saved['days'][d.day] if saved else None) for d in days]
    notice = report.BANNER if cfg['synthetic'] else 'Private historical model — not realized savings.'
    data = dict(notice=notice, engine=engine, hashes=hashes, config=cfg, days=evaluated, summary=ledger.aggregate(evaluated))
    record = dict(notice=notice, engine=engine, inputs=fingerprint,
                  days={d['day']: {m: d['runs'][m]['decisions'] for m in ('insertion', 'policy')} for d in evaluated})
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp)/'results'
        dest.mkdir()
        for name, obj in [('decisions', record), ('report', data)]:
            (dest/(name+'.json')).write_text(report.json_text(obj), encoding='utf-8')
        report.reconciliation(data, dest/'orders.csv')
        (dest/'report.html').write_text(report.html(data), encoding='utf-8')
        dest.rename(output)
    return data


def main():
    os.umask(0o077)
    if sys.argv[1:2] == ['fleet']:
        import fleet
        return fleet.main(sys.argv[2:])
    parser = argparse.ArgumentParser(description='Tourmill Replay · private historical pilot · no live dispatch')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('fleet', help='v2 staffed van decision memo; see fleet --help')
    demo = commands.add_parser('example', help='generate and run a fictional week; optional fresh output directory')
    demo.add_argument('directory', type=Path, nargs='?')
    for name, help_text in [('validate', 'check bundle and historical commitments without invoking Rust'),
                            ('replay', 'run recorded decisions and both directed road policies'),
                            ('report', 'verify and reprice saved decisions, without invoking Rust')]:
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument('input', type=Path, help='folder with config.json and ten CSVs')
        if name == 'report':
            sub.add_argument('decisions', type=Path, help='decisions.json from replay')
        if name != 'validate':
            sub.add_argument('output', type=Path, help='new private output directory')
    args = parser.parse_args()
    if args.command == 'example':
        parent = HERE/'.local'
        parent.mkdir(exist_ok=True)
        base = args.directory or Path(tempfile.mkdtemp(prefix='week-', dir=parent))
        if args.directory:
            base.mkdir(parents=True, exist_ok=False)
        args.input, args.output = base/'input', base/'results'
        example.generate(args.input)
    if args.command == 'validate':
        _, days, _ = load(args.input)
        problems = validate(days)
        print(f'{len(days)} days checked; {len(problems)} historical exceptions.')
        for line in problems:
            print(line, file=sys.stderr)
        return int(bool(problems))
    data = run(args.input, args.output, getattr(args, 'decisions', None))
    print(report.BANNER if data['config']['synthetic'] else 'Private modeled results only.')
    print('Report:', (args.output/'report.html').resolve())
    if data['summary']['reason']:
        print('Savings withheld:', data['summary']['reason'])
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Invalid as exc:
        print(exc, file=sys.stderr)
    except (OSError, subprocess.SubprocessError):
        print('Local file or build error. Check paths, fresh output directory and Cargo installation.', file=sys.stderr)
    except (KeyError, IndexError, ValueError, TypeError, AttributeError, RecursionError):
        print('Invalid saved decision structure or input. No results published.', file=sys.stderr)
    sys.exit(2)
