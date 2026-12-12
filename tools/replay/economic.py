"""Pinned Wave 6B protocol and physical replay. No experiment imports."""
import hashlib
import subprocess
from copy import copy, deepcopy

import road
from inputs import HERE, MIN, Invalid, check
from simulation import State, links, visible
from terms import RESERVE, feasible, invoice

PIN = '7865fa498ff627ff92d0441071a40700a46f38eb2a9965f634e4401c3995bd36'
REVISION = '9b982dff8fa3ea36f8b4c48070c9fb71fba8be27'
TARGET = HERE/'.local'/'economics-build'
POLICIES = ('road', 'myopic', 'candidate')


def build():
    source = road.ROOT/'src'/'economics'
    digest = hashlib.sha256(b''.join((source/name).read_bytes() for name in
                            ('Cargo.toml','Cargo.lock','main.rs','controls.rs','search.rs'))).hexdigest()
    check(digest == PIN, 'engine', 'unsupported: Wave 6B source drift')
    insertion = road.build()  # also pins the shared build overlay and directed policy
    subprocess.run(['cargo','build','--offline','--release','--locked','--manifest-path',
                    str(source/'Cargo.toml'),'--target-dir',str(TARGET)], cwd=road.ROOT, check=True)
    return TARGET/'release'/'economic_dispatch', insertion


def payload(d, s, new, seed):
    raw, ids = road.encode(s, new, seed)
    header, matrix = raw.split(b'\n', 1)
    r, c = s.cfg['rates'], s.cfg
    fields = [r['per_km'], r['overtime_hour'], c['sunk_until_min'], r['change'], c['cutoff_min'], s.slots]
    for i in new:
        j = s.known[i]
        q = visible(d, i) or {}
        # A committed margin is a constant across legal choices, not revenue.
        fields.extend([j.get('margin') or 0, j.get('decline_penalty') or 0,
                       int(j['tier'] == 'committed'), int(bool(q.get('eligible') and s.slots))])
        fields.extend(q.get(k, 0) for k in ('fee','expires_min','pickup_min','start_min','capacity'))
    return header+b' '+(' '.join(map(str, fields))+'\n').encode('ascii')+matrix, ids


def decode(raw, ids, fleet):
    try:
        ready, clock, internal, external, declined, *tail = raw.splitlines()
        im, *inside = internal.split()
        em, *outside = external.split()
        dm, *refused = declined.split()
        check((im, em, dm) == (b'I', b'E', b'D'), 'engine', 'bad economic action headers')
        # Route grammar and clock checks are identical to the road binary.
        frame = b'\n'.join([ready, clock, b'A '+b' '.join(inside), b'R '+b' '.join(outside+refused), *tail])
        plan, a, rest = road.decode(frame, ids, fleet)
        return plan, a, rest[:len(outside)], rest[len(outside):]
    except ValueError:
        raise Invalid('engine: malformed economic reply or deadline exceeded') from None


def unsupported(d, s, new):
    # controls::fallback and search::finish assert mandatory recourse even
    # when *all* insertions are removed. Never fake an option or a large fine.
    must = [i for i in new if s.known[i]['tier'] == 'committed']
    if len(must) > s.slots:
        return 'unsupported: insufficient daily slots for mandatory recourse'
    if not all(feasible(d, i) for i in must):
        return 'unsupported: no binding, feasible recourse for every commitment'
    return None


def propose(d, s, new, seed, mode, binaries, reason):
    if reason:
        priority = sorted(new, key=lambda i: s.known[i]['tier'] != 'committed')
        plan, a, rejected = road.decide(binaries[1], 'insertion', s, priority, seed)
        outside = []
        for i in sorted(rejected, key=lambda i: s.known[i]['tier'] != 'committed'):
            if len(outside) < s.slots and feasible(d, i):
                outside.append(i)
        return plan, a, outside, [i for i in rejected if i not in outside]
    check(mode in POLICIES, 'engine', 'unknown economic mode')
    raw, ids = payload(d, s, new, seed)
    try:
        answer = subprocess.run([binaries[0], mode], input=raw, capture_output=True, timeout=3, check=True)
    except subprocess.SubprocessError:
        raise Invalid('engine: economic process failed; no scored substitute') from None
    return decode(answer.stdout, ids, len(s.trucks))


class MarketState(State):
    def batch(self, d, mode, at, event, seed, binaries, saved):
        self.advance(at)
        for i in event['cancel']:
            r = self.results[i]
            if r['action'] == 'external' and at < r['start']:
                # State.cancel handles timing and custody; the price varies with pickup.
                r['quoted_cancel'] = invoice(visible(d, i), at, 'canceled')[1]
        self.cancel(event['cancel'])
        new = event['release']
        self.known.update((i, d.jobs[i]) for i in new)
        self.verify(self.plan, set())
        reason = None
        locations = None
        if mode == 'incumbent':
            plan, a, rest, locations = self.incumbent(d, new)
            ext = [i for i in rest if d.assignments[i][0] == 'external']
            refused = [i for i in rest if i not in ext]
        else:
            reason = unsupported(d, self, new)
            if saved is not None:
                plan = deepcopy(saved['plan'])
                a, ext, refused = saved['internal'], saved['external'], saved['refused']
            elif not new:
                plan, a, ext, refused = deepcopy(self.plan), [], [], []
            else:
                plan, a, ext, refused = propose(d, self, new, seed, mode, binaries, reason)
        check(sorted(a+ext+refused) == sorted(new), 'decision', 'invalid three-way partition')
        check(len(ext) <= self.slots and all(feasible(d, i) for i in ext),
              'decision:external', 'ineligible quote or daily capacity exhausted')
        check(mode == 'incumbent' or reason or all(self.known[i]['tier'] == 'optional' for i in refused),
              'decision:decline', 'native mandatory decline')
        self.schedule = self.verify(plan, set(a), locations)
        before = links(self.plan, self.pending)
        after = links(plan, self.pending)
        changed = sorted(i for i in before if before[i] != after[i])
        self.plan = plan
        self.pending.update(a)
        for i in a:
            self.results[i] = dict(action='internal')
        for i, (idx, _) in links(plan, self.pending).items():
            self.results[i]['van'] = self.trucks[idx].van
        for i in ext:
            q = visible(d, i)
            self.results[i] = dict(action='external', status='completed', start=q['start_min']*MIN,
                                   van='', fee=q['fee'], cancel_fee=0)
        for i in refused:
            action = d.assignments[i][0] if mode == 'incumbent' else (
                'unserved' if self.known[i]['tier'] == 'committed' else 'declined')
            self.results[i] = dict(action=action, status=action, start=None, van='')
        record = dict(at_ms=at, seed=seed, slots_before=self.slots, plan=deepcopy(plan), internal=a,
                      external=ext, refused=refused, changed=changed, diagnostic=reason)
        self.slots -= len(ext)
        if saved is not None:
            check(record == saved, 'decisions', 'saved action drift')
        return record

    def finish(self, d, records):
        self.advance(self.cfg['shift_min']*MIN)
        activity, served, cancels = self.audit_physical(d)
        for t in self.trucks:
            activity[t.van]['last'] = max((end for k, _, end, _ in t.log if k == 'unload'), default=0)
        for i, r in self.results.items():
            if r['action'] == 'internal':
                check((i in served) != (i in self.canceled) and
                      r['status'] == ('completed' if i in served else 'canceled'), 'audit', 'open internal job')
            elif r['action'] == 'external':
                q = visible(d, i)
                start = q['start_min']*MIN
                canceled = cancels.get(i, start) < start
                status = 'canceled' if canceled else 'completed'
                expected = (0, 0) if canceled and cancels[i] < q['pickup_min']*MIN else (
                    (0, q['fee']) if canceled else (q['fee'], 0))
                check(feasible(d, i) and r['status'] == status and r['start'] == (None if canceled else start)
                      and (r['fee'], r['cancel_fee']) == expected, 'audit', 'bad pickup billing or service')
                r.pop('quoted_cancel', None)
            else:
                check(r['action'] == r['status'] and (r['action'] == 'unserved' or
                      (r['action'] == 'declined' and d.jobs[i]['tier'] == 'optional')), 'audit', 'unresolved work')
        return dict(jobs=self.results, activity=activity, changes=sum(len(r['changed']) for r in records),
                    diagnostics=[r['diagnostic'] for r in records if r['diagnostic']],
                    executed={t.van: t.log for t in self.trucks})


def simulate(d, mode, binaries=None, saved=None):
    s = MarketState(d)
    if saved is not None:
        check(type(saved) is list and len(saved) == len(d.events), 'decisions', 'incomplete day')
    records = []
    for k, (at, event) in enumerate(d.events.items()):
        records.append(s.batch(d, mode, at, event, d.cfg['seed']+104729*k, binaries,
                               None if saved is None else saved[k]))
    return s.finish(d, records), records


def scenario(day, size, percent=100, zero=False):
    d = copy(day)
    d.cfg = deepcopy(day.cfg)
    d.fleet, d.sources = day.fleet.copy(), day.sources.copy()
    if size == 'plus':
        d.fleet[RESERVE] = []
        d.sources['fleet', RESERVE] = 'reserve'
    if size == 'minus':
        # Select from the opening roster, not from later movements. A recorded
        # commitment or distance can disqualify this arm, never select another.
        idle = [v for v in sorted(d.fleet) if not d.fleet[v]]
        if len(d.fleet) < 2 or not idle:
            return None
        v = idle[-1]
        if (v not in day.activity or day.activity[v]['mm'] or
                any(driver == v for _, driver, _ in day.assignments.values())):
            return None
        del d.fleet[v]
    if zero:
        d.cfg['rates'].update(change=0, overtime_hour=0)
    d.quotes = deepcopy(day.quotes)
    for q in d.quotes.values():
        if q['eligible']:
            q['fee'] = (q['fee']*percent+50)//100
    return d
