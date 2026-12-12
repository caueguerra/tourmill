"""Fixed local adapter for one development episode. No experiment imports or writes."""
import copy
import json
import os
from pathlib import Path
import selectors
import struct
import subprocess
import sys

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent
sys.path.insert(0, str(ROOT / 'bench/economics'))
from oracle import Account, rounded
from scenarios import table, require

BINARY = DEMO / 'target/economics/release/economic_dispatch'
EXAMPLE = ROOT / 'report/wave6b/example.json'


def payload(account, seed):
    # Match run.encode + panel.payload without importing either module: their
    # top-level code loads research manifests. Only released IDs go on the wire.
    state = account.state
    spec = state.spec
    jobs = [state.jobs[i] for i in range(len(state.jobs))]
    fields = [seed, state.now, spec['close'], spec['reload'], spec['capacity'], len(state.trucks), len(jobs)]

    def sequence(items):
        fields.extend([len(items), *items])

    for j in jobs:
        fields.extend([*j['xy'], j['release'], j['open'], j['due'], j['service'], j['demand']])
    sequence(sorted(state.new))
    sequence(sorted(state.canceled))
    for truck, trips in zip(state.snapshot(), state.plan):
        lock = truck['lock'] or {}
        fields.extend([truck['node'], truck['available'], truck['load'],
                       {'travel': 1, 'service': 2}.get(lock.get('kind'), 0), lock.get('end', 0)])
        sequence(truck['onboard'])
        fields.append(len(trips))
        for trip in trips:
            sequence(trip)
    fields.extend(account.rates[k] for k in ('km', 'hour', 'sunk_until', 'churn', 'cutoff'))
    fields.append(account.slots)
    for i in sorted(state.new):
        j = jobs[i]
        fields.extend([j['margin'], j['penalty'], int(j['mandatory']), int(j['eligible'])])
        fields.extend((j['quote'] or {}).get(k, 0) for k in ('fee', 'valid_until', 'pickup', 'start', 'capacity'))
    vertices = [j['vertex'] for j in jobs]
    pack = struct.Struct(f'<{len(vertices)}I').pack
    matrices = b''.join(pack(*(state.table[unit][a][b] for b in vertices))
                        for unit in ('ms', 'mm') for a in vertices)
    return (' '.join(map(str, fields)) + '\n').encode('ascii') + matrices


def decide(policy, data):
    require(policy in ('candidate', 'road', 'myopic'), 'invalid policy')
    # Shares the bridge process group, killed as a unit by the HTTP server.
    with subprocess.Popen([BINARY, policy], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env={}, bufsize=0) as proc:
        try:
            # The process group's outer watchdog also covers startup and pipe writes.
            require(proc.stdin.write(data) == len(data), 'short write')
            proc.stdin.close()
            raw = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    require(selector.select(timeout=1), 'batch timeout')
                    chunk = os.read(proc.stdout.fileno(), 8192)
                    if not chunk:
                        break
                    raw.extend(chunk)
                    require(len(raw) <= 65536, 'oversized response')
            require(proc.wait(timeout=1) == 0, 'solver failed')
        except BaseException:
            proc.kill()
            raise
    ready, clock, *lines, end = raw.decode('ascii').splitlines()
    ns = int(clock)
    require(ready == 'READY' and end == 'END' and 0 < ns < 100_000_000, 'invalid or late decision')
    decision = dict(ms=ns / 1_000_000, plan=[])
    for name in ('internal', 'external', 'declined'):
        marker, *ids = lines.pop(0).split()
        require(marker == name[0].upper(), 'unexpected action')
        decision[name] = list(map(int, ids))
    for i, line in enumerate(lines):
        driver, count, *tokens = map(int, line.split())
        require(driver == i and 0 < count <= 142, 'invalid manifest')
        trips = []
        for _ in range(count):
            size = tokens.pop(0)
            require(0 <= size <= len(tokens), 'invalid trip')
            trips.append(tokens[:size])
            del tokens[:size]
        require(not tokens, 'trailing stops')
        decision['plan'].append(trips)
    return decision


def run(example, settings, policy):
    day = copy.deepcopy(example['episode'])
    for name in ('km', 'hour', 'churn'):
        day['rates'][name] = settings[name]
    account = Account(day, table('dc'))
    decisions = []
    for i, batch in enumerate(day['events']):
        for job in batch['arrivals']:
            quote = job['quote']
            if quote:
                quote['fee'] = rounded(quote['fee'] * settings['percent'], 100)
        account.reveal(batch)
        step = decide(policy, payload(account, example['seed'] + i * 104729))
        step['changed'] = account.apply(copy.deepcopy(step['plan']), step['internal'],
                                        step['external'], step['declined'])
        decisions.append(step)
    return dict(policy=policy, decisions=decisions, ledger=account.finish(), executed=account.state.log)


def main():
    example = json.loads(EXAMPLE.read_text())
    require(example['day'] == 'econ-dev-04' and example['seed'] == 10831, 'wrong fixture')
    if sys.argv[1:] == ['--check']:
        require(sys.version_info >= (3, 10) and os.access(BINARY, os.X_OK) and
                table('dc')['xy'][0] == example['episode']['initial']['requests'][0]['xy'], 'missing engine or data')
        return
    settings = json.load(sys.stdin)
    require(settings['fixture'] == example['day'], 'unknown day')
    for key, lo, hi in [('percent', 10, 300), ('km', 0, 500), ('hour', 0, 15000), ('churn', 0, 5000)]:
        require(type(settings[key]) is int and lo <= settings[key] <= hi, 'invalid rate')
    modes = [settings['policy']]
    if settings['against'] != 'recorded':
        modes.insert(0, settings['against'])
    json.dump([run(example, settings, mode) for mode in modes], sys.stdout, separators=(',', ':'), allow_nan=False)


if __name__ == '__main__':
    main()
