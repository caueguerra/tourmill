"""Fresh dispatch latency comparison. No campaign, scored cases or trial issuance."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import math
import platform
import statistics as stats
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns as clock

if __package__:
    from .worker import Worker, run_once
else:
    from worker import Worker, run_once

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'demo'))
# The demo adapter uses only the road tables and cash/vehicle accounting
# modules. Importing the campaign drivers would also load scored manifests.
from economic_bridge import Account, payload as economic_payload, require, table
from scenarios import AREAS, PROFILES, LOW, day
sys.path.insert(0, str(ROOT / 'tools/replay'))
from road import _matrix_rows

BIN = ROOT / 'src/fast_dispatch/target/release'
VARIANTS = ('stock', 'fast', 'worker')
SOURCES = ('service/main.rs', 'service/hybrid.rs', 'service/search.rs', 'service/Cargo.toml',
           'service/Cargo.lock', 'economics/controls.rs', 'economics/search.rs',
           'road/candidate.rs', 'road/build.rs', 'dynamic.rs')
FROZEN = 'efe1ff70656a6752159a1fc6707c15aaeeee02d9804101485bd7c961c2e363f6'


def build():
    digest = hashlib.sha256(b''.join((ROOT/'src'/name).read_bytes() for name in SOURCES)).hexdigest()
    require(digest == FROZEN, 'reference source drift')
    for crate in ('service', 'fast_dispatch'):
        subprocess.run(['cargo', 'build', '--offline', '--locked', '--release', '--manifest-path',
                        ROOT/'src'/crate/'Cargo.toml', '--target-dir', BIN.parent], check=True)
    return dict(stock=BIN/'service_dispatch', fast=BIN/'fast_dispatch')


def fixture(number, cohort):
    """Fresh independent streams, with IDs assigned in release order."""
    area = AREAS[number % len(AREAS)]
    profile = PROFILES[number % len(PROFILES)]
    key = number + {'standard': 0, 'large': 10000, 'trickle': 20000}[cohort]
    rates = dict(km=63, hour=3100, sunk_until=181, churn=150, cutoff=228,
                 base_fee=1400 if profile == 'expensive' else 530,
                 quote_km=150 if profile == 'expensive' else 90)
    spec = dict(demand_seed=96000000 + key, cost_seed=97000000 + key,
                active=5 + number % 2, reserve=1 + (number // 2) % 2,
                profile=profile, area=area, rates=rates, slack=4)
    if cohort == 'trickle':
        spec.update(active=2, reserve=2)
    obj = day(spec)
    if cohort == 'trickle':
        # A separate process-amortization diagnostic. 20 initial deliveries,
        # then one at a time until the 64-order replay size limit. The quote
        # fields, deadlines and cancellation targets follow the new clock.
        arrivals = [j for b in obj['events'] for j in b['arrivals']][:44]
        batches = []
        for i, job in enumerate(arrivals):
            at = 12 + 4*i
            shift_release(job, at - job['release'])
            cancel = [arrivals[i-3]['id']] if i % 7 == 6 else []
            batches.append(dict(time=at, arrivals=[job], cancel=cancel, slots=1))
        obj['events'] = batches
    if cohort == 'large':
        # Use independent demand and money draws. Same area and depot, but
        # identical vertices can now appear at different delivery IDs.
        extra = day(dict(spec, demand_seed=98000000 + key, cost_seed=99000000 + key))
        initial = obj['initial']
        offset = len(initial['requests']) - 1
        for job in extra['initial']['requests'][1:]:
            job['id'] += offset
            initial['requests'].append(job)
        for trips in extra['initial']['plan']:
            initial['plan'].append([[v + offset for v in trip] for trip in trips])
        initial['spec']['fleet'] = len(initial['plan'])
        batches = []
        next_id = len(initial['requests'])
        remap = [{}, {}]
        for pair in zip(obj['events'], extra['events'], strict=True):
            for stream, batch in enumerate(pair):
                delta = 8 * stream
                batch['time'] += delta
                batch['cancel'] = [remap[stream][v] for v in batch['cancel']]
                for job in batch['arrivals']:
                    remap[stream][job['id']] = next_id
                    job['id'] = next_id
                    next_id += 1
                    shift_release(job, delta)
                batches.append(batch)
        obj['events'] = batches
    return obj, table(area), 100000000 + key


def shift_release(job, delta):
    for field in ('release', 'open', 'due'):
        job[field] += delta
    if job['quote']:
        for field in ('pickup', 'start', 'valid_until'):
            job['quote'][field] += delta


class Encoder:
    """Per-day append-only matrix, keyed by released vertices, not job IDs."""
    def __init__(self, roads):
        ms, mm = roads['ms'], roads['mm']
        self.arc = lambda a, b: (ms[a][b], mm[a][b])

    def encode(self, account, seed, recent):
        state = account.state
        spec = state.spec
        jobs = [state.jobs[i] for i in range(len(state.jobs))]
        fields = [seed, state.now, spec['close'], spec['reload'], spec['capacity'], len(state.trucks), len(jobs)]

        def sequence(values):
            fields.extend([len(values), *values])

        for j in jobs:
            fields.extend([*j['xy'], j['release'], j['open'], j['due'], j['service'], j['demand']])
        sequence(sorted(state.new))
        sequence(sorted(state.canceled))
        for truck, trips in zip(state.snapshot(), state.plan, strict=True):
            lock = truck['lock'] or {}
            fields.extend([truck['node'], truck['available'], truck['load'],
                           {'travel': 1, 'service': 2}.get(lock.get('kind'), 0), lock.get('end', 0)])
            sequence(truck['onboard'])
            fields.append(len(trips))
            for trip in trips:
                sequence(trip)
        fields.extend(account.rates[k] for k in ('km', 'hour', 'sunk_until', 'churn', 'cutoff'))
        fields.append(account.slots)
        for v in sorted(state.new):
            j = state.jobs[v]
            quote = j['quote'] or {}
            fields.extend([j['margin'], j['penalty'], int(j['mandatory']), int(j['eligible'])])
            fields.extend(quote.get(k, 0) for k in ('fee', 'valid_until', 'pickup', 'start', 'capacity'))
        fields.extend(sum(x[i] for x in recent[-2:]) for i in range(4))
        header = (' '.join(map(str, fields)) + '\n').encode()
        vertices = [j['vertex'] for j in jobs]
        ms, mm = _matrix_rows(self, vertices)
        return b''.join([header, *ms, *mm])


def payload(account, seed, recent):
    # Reference service wire format: the unmodified economic serializer plus
    # the four observable counters sent by Wave 6C after the quote fields.
    header, matrices = economic_payload(account, seed).split(b'\n', 1)
    counts = [sum(x[i] for x in recent[-2:]) for i in range(4)]
    return header + (' ' + ' '.join(map(str, counts)) + '\n').encode() + matrices


def decode(raw, fleet, profile):
    stamp, *rows, end = raw.splitlines()
    ns, *init = map(int, stamp.split())
    require(0 < ns < 100_000_000 and end == b'END' and len(rows) == fleet + 3, 'late or incomplete')
    require(len(init) == int(profile) and (not init or 0 < init[0] < ns), 'bad timing')
    groups = []
    for marker in (b'I', b'E', b'D'):
        tag, *ids = rows.pop(0).split()
        require(marker == tag, 'bad header')
        groups.append(list(map(int, ids)))
    plan = []
    for i, row in enumerate(rows):
        tokens = iter(map(int, row.split()))
        driver, count = next(tokens), next(tokens)
        require(driver == i and count > 0, 'bad driver')
        trips = []
        for _ in range(count):
            size = next(tokens)
            require(size >= 0, 'bad size')
            trips.append([next(tokens) for _ in range(size)])
        require(next(tokens, None) is None, 'trailing data')
        plan.append(trips)
    return ns, init[0] if init else None, plan, groups


def execute(case, variant, binaries):
    obj, roads, seed = case
    require(variant in VARIANTS, 'unknown variant')
    fast = variant != 'stock'
    binary = binaries['fast' if fast else 'stock']
    # Keep per-day startup/finalization in the denominator. Do not time
    # input generation, comparison of traces, Cargo or reading road files.
    started = clock()
    account = Account(obj, roads)
    encoder = Encoder(roads) if fast else None
    recent, trace, samples = [], [], []
    ctx = Worker(binary, 'profile') if variant == 'worker' else nullcontext()
    with ctx as worker:
        ready = clock()
        for i, batch in enumerate(obj['events']):
            begin = clock()
            account.reveal(batch)
            revealed = clock()
            args = (account, seed + i * 104729, recent)
            data = encoder.encode(*args) if fast else payload(*args)
            encoded = clock()
            raw = worker.request(data) if worker else run_once(binary, 'profile' if fast else 'candidate', data)
            returned = clock()
            ns, init, plan, groups = decode(raw, len(account.state.trucks), fast)
            decoded = clock()
            changed = account.apply(plan, *groups)
            low = {j['id'] for j in batch['arrivals'] if j['margin'] <= LOW}
            recent.append((len(batch['arrivals']), len(groups[2]), len(low), len(low.intersection(groups[2]))))
            checked = clock()
            # Output includes the ordered partitions, every vehicle and every
            # manifest. Keep bytes for comparison; State mutates plans later.
            trace.append((data, raw.partition(b'\n')[2], changed))
            row = dict(total=checked-begin, reveal=revealed-begin, encode=encoded-revealed,
                       native=ns, transport=returned-encoded-ns, decode=decoded-returned,
                       verify=checked-decoded)
            if fast:
                row.update(initialize=init, search=ns-init)
            samples.append(row)
    ledger = account.finish()
    end = clock()
    return (trace, ledger, account.state.log), dict(elapsed=end-started, setup=ready-started,
                                                   finish=end-checked, samples=samples)


def verify(reference, observed):
    require(len(reference[0]) == len(observed[0]), 'missing batch')
    for i, (a, b) in enumerate(zip(reference[0], observed[0])):
        for name, x, y in zip(('payload', 'decision', 'disruptions'), a, b):
            require(x == y, f'{name} differs at batch {i}')
    require(reference[1] == observed[1], 'ledger differs')
    require(reference[2] == observed[2], 'vehicle execution differs')


def summarize(runs):
    out = {}
    for variant in VARIANTS:
        days = [r[variant] for r in runs]
        samples = [s for d in days for s in d['samples']]
        means = {key: stats.mean(s[key] for s in samples)/1e6 for key in samples[0]}
        def p95(key):
            return sorted(s[key] for s in samples)[math.ceil(.95*len(samples))-1]/1e6
        mean = sum(d['elapsed'] for d in days)/len(samples)/1e6
        out[variant] = dict(mean_ms=mean, stages_ms=means, setup_finish_ms=mean-means['total'],
                            batch_p95_ms=p95('total'), native_p95_ms=p95('native'),
                            max_native_ms=max(s['native'] for s in samples)/1e6,
                            batches=len(samples), speedup=out['stock']['mean_ms']/mean if out else 1.0)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--days', type=int, default=12, help='standard days')
    parser.add_argument('--large', type=int, default=4, help='two-stream days')
    parser.add_argument('--trickle', type=int, default=4, help='single-arrival days')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    counts = dict(standard=args.days, large=args.large, trickle=args.trickle)
    require(all(0 < n < 10000 for n in counts.values()) and args.repeats > 0, 'invalid count')
    binaries = build()
    result = dict(reference=FROZEN, python=platform.python_version(), machine=platform.machine(), os=platform.system(),
                  rust=subprocess.check_output(['rustc', '-V'], text=True).strip(),
                  binaries={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in binaries.items()},
                  repeats=args.repeats, cohorts={})
    for cohort, n in counts.items():
        runs = []
        for day_id in range(n):
            case = fixture(day_id, cohort)
            baseline = None
            for rep in range(args.repeats):
                shift = (day_id + rep) % len(VARIANTS)
                order = VARIANTS[shift:] + VARIANTS[:shift]
                run = dict(fixture=day_id, repetition=rep, order=order)
                traces = {}
                for v in order:
                    traces[v], run[v] = execute(case, v, binaries)
                if baseline is None:
                    baseline = traces['stock']
                for v in order:
                    verify(baseline, traces[v])
                runs.append(run)
        summary = summarize(runs)
        result['cohorts'][cohort] = dict(days=n, summary=summary, runs=runs)
        print(cohort, json.dumps(summary, indent=2), flush=True)
    result['parity'] = True
    args.output.write_text(json.dumps(result, separators=(',', ':')) + '\n')


if __name__ == '__main__':
    main()
