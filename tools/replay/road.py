"""Wave 6A adapter. No research imports, interpolation, or future vertices."""
import hashlib
import struct
import subprocess
from pathlib import Path
from inputs import HERE, DEPOT, MIN, Invalid, check

ROOT = HERE.parents[1]
REVISION = '2e293e2bbbba6d5c7c4293953c9af1af87a4c8f3'
PIN = 'e4cd061308527fdad442480c0452fb2544f15f7af68f286c05df3283a41d5e20'
SOURCES = ['road/build.rs', 'road/Cargo.toml', 'road/Cargo.lock', 'road/candidate.rs',
           'dynamic.rs', 'bin/road_dispatch.rs']
TARGET = HERE / '.local' / 'build'


def build():
    digest = hashlib.sha256(b''.join((ROOT/'src'/s).read_bytes() for s in SOURCES)).hexdigest()
    check(digest == PIN, 'engine', 'source differs from frozen Wave 6A')
    subprocess.run(['cargo', 'build', '--offline', '--locked', '--release', '--manifest-path',
                    'src/road/Cargo.toml', '--target-dir', str(TARGET)], cwd=ROOT, check=True)
    return TARGET / 'release' / 'road_dispatch'


def _matrix_rows(state, ids):
    """Pack only newly visible directed pairs; arcs are fixed for one replay state."""
    arc = state.arc
    source, prior, times, distances = getattr(state, '_wire_rows', None) or (None, [], [], [])
    if source is not arc or ids[:len(prior)] != prior:
        prior, times, distances = [], [], []
    if len(prior) == len(ids):
        return times, distances

    # A lookup or packing failure must force a clean rebuild on retry.
    state._wire_rows = None

    # Old rows need only the new columns. New rows need every column, including
    # the reverse arcs, which need not have the same time or distance.
    added = ids[len(prior):]
    suffix = struct.Struct(f'<{len(added)}I').pack
    full = struct.Struct(f'<{len(ids)}I').pack
    times = times + [b''] * len(added)
    distances = distances + [b''] * len(added)
    for i, a in enumerate(ids):
        cols, pack = (added, suffix) if i < len(prior) else (ids, full)
        ms, mm = [], []
        for b in cols:
            pair = (0, 0) if a == b else arc(a, b)
            ms.append(pair[0])
            mm.append(pair[1])
        times[i] += pack(*ms)
        distances[i] += pack(*mm)

    # Publish only complete rows, independent of the ID list returned to callers.
    state._wire_rows = (arc, ids.copy(), times, distances)
    return times, distances


def encode(state, new, seed):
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
    header = (' '.join(map(str, fields))+'\n').encode('ascii')
    times, distances = _matrix_rows(state, ids)
    return b''.join([header, *times, *distances]), ids


def decode(raw, ids, fleet):
    def expect(ok):
        check(ok, 'engine', 'malformed response or native deadline exceeded')

    def external(n):
        expect(0 < n < len(ids))
        return ids[n]

    try:
        ready, elapsed, accept, reject, *rows, end = raw.decode('ascii').splitlines()
        expect(ready == 'READY' and end == 'END' and 0 < int(elapsed) < 100_000_000)
        expect(len(rows) == fleet)
        plan = []
        for idx, row in enumerate(rows):
            nums = iter(map(int, row.split()))
            expect(next(nums) == idx)
            n = next(nums)
            expect(1 <= n <= len(ids))
            trips = []
            for _ in range(n):
                size = next(nums)
                expect(0 <= size < len(ids))
                trips.append([external(next(nums)) for _ in range(size)])
            expect(next(nums, None) is None)
            plan.append(trips)
        a, *admitted = accept.split()
        r, *declined = reject.split()
        expect(a == 'A' and r == 'R')
        return plan, [external(int(x)) for x in admitted], [external(int(x)) for x in declined]
    except (StopIteration, ValueError):
        raise Invalid('engine: malformed response or native deadline exceeded') from None


def decide(exe, mode, state, new, seed):
    check(mode in ('policy', 'insertion'), 'engine', 'unsupported mode')
    data, ids = encode(state, new, seed)
    try:
        result = subprocess.run([exe, mode], input=data, capture_output=True, timeout=3, check=True)
    except subprocess.SubprocessError:
        raise Invalid('engine: road decision failed; no substitute routes') from None
    return decode(result.stdout, ids, len(state.trucks))
