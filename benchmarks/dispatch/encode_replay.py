"""Run `python3 -B benchmarks/dispatch/encode_replay.py` from the repo root.

Median and raw milliseconds per synthetic day of encoding only (raw[0] before,
raw[1] after). No input files, engine builds, subprocesses or simulation timing.
Cases beyond the 64-order importer limit are encoder scaling tests only.
"""
import json
import struct
import sys
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools' / 'replay'))
import road
from inputs import DEPOT, MIN
from simulation import State


def original_encode(state, new, seed):
    """Frozen pre-incremental road.encode, including the header and final copy."""
    ids = [DEPOT, *state.known]
    index = {i: k for k, i in enumerate(ids)}
    cfg = state.cfg
    fields = [seed, state.now/MIN, cfg['shift_min'], cfg['reload_min'], cfg['capacity'],
              len(state.trucks), len(ids), 0, 0, 0, 0, cfg['shift_min'], 0, 0]

    def seq(values):
        fields.extend([len(values), *(index[v] for v in values)])

    for j in state.known.values():
        fields.extend([0, 0, j['release']/MIN, j['open']/MIN, j['due']/MIN, j['service']/MIN, j['qty']])
    seq(new)
    seq(sorted(state.canceled))
    for t, trips in zip(state.trucks, state.plan, strict=True):
        ready = max(state.now, t.ready)
        if t.lock == 'travel' and t.node == DEPOT:
            ready += cfg['reload_min']*MIN
        fields.extend([index[t.node], ready/MIN, state.load(t.onboard),
                       {None: 0, 'travel': 1, 'service': 2}[t.lock], t.ready/MIN if t.lock else 0])
        seq(t.onboard)
        fields.append(len(trips))
        for trip in trips:
            seq(trip)
    data = bytearray((' '.join(map(str, fields))+'\n').encode('ascii'))
    for unit in (0, 1):
        for a in ids:
            for b in ids:
                data.extend(struct.pack('<I', 0 if a == b else state.arc(a, b)[unit]))
    return bytes(data), ids


def fixture(stops, batch, initial):
    rng = Random(93141)
    jobs, releases = {}, {}
    fleet = {f'van-{k}': [] for k in range(7)}
    for k in range(stops):
        key = f'job-{k:03d}'
        at = 0 if k < initial else (1 + (k-initial)//batch)*MIN
        jobs[key] = dict(release=at, open=at, due=270*MIN, service=2*MIN, qty=1)
        if at:
            releases.setdefault(at, []).append(key)
        else:
            fleet[f'van-{k % len(fleet)}'].append(key)
    ids = [DEPOT, *jobs]
    # The longest duration is shorter than any two-hop path.
    arcs = {(a, b): (rng.randrange(150000, 300000), rng.randrange(1, 900000))
            for a in ids for b in ids if a != b}
    day = SimpleNamespace(jobs=jobs, arcs=arcs, fleet=fleet,
                          sources={('fleet', van): 'fixture' for van in fleet},
                          cfg=dict(shift_min=300, capacity=18, reload_min=5, courier_slots=0))
    return day, releases


def bench(stops, batch, initial, repeat=5):
    day, releases = fixture(stops, batch, initial)
    encoders = (original_encode, road.encode)
    raw = [[], []]
    mismatch = 0
    for rep in range(repeat):
        state = State(day)  # cold cache at the start of every day
        elapsed = [0, 0]
        for k, (at, new) in enumerate(releases.items()):
            state.now = at
            state.known.update((i, day.jobs[i]) for i in new)
            seed = 123 + 104729*k
            results = [None, None]
            # Alternate who sees each batch first. Compare bytes and ID lists
            # outside the timed region, without keeping a day's frames alive.
            for i in ((0, 1) if (rep+k) % 2 else (1, 0)):
                encode = encoders[i]
                start = perf_counter_ns()
                results[i] = encode(state, new, seed)
                elapsed[i] += perf_counter_ns() - start
            mismatch += results[0] != results[1]
        for i in (0, 1):
            raw[i].append(elapsed[i] / 1_000_000)
    before, after = map(median, raw)
    return dict(name=f'{stops} stops · {len(releases)} batches', before=before, after=after,
                speedup=before/after, mismatch=mismatch, raw=raw)


if __name__ == '__main__':
    cases = [(64, 2, 0), (120, 8, 48), (120, 2, 0), (240, 4, 0), (240, 2, 0)]
    print(json.dumps([bench(*case) for case in cases]))
