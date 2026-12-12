"""Integer road ledger. Every run owns its projected locks, cargo and execution log."""
from copy import deepcopy
from dataclasses import dataclass, field
from inputs import MIN, DEPOT, Invalid, check
import road


@dataclass
class Truck:
    van: str
    node: str = DEPOT
    ready: int = 0
    lock: str | None = None
    onboard: list = field(default_factory=list)
    log: list = field(default_factory=list)


def links(plan, old):
    result = {}
    for k, trips in enumerate(plan):
        seq = [i for trip in trips for i in trip if i in old]
        for i, successor in zip(seq, seq[1:] + [None]):
            result[i] = (k, successor)
    return result


def visible(d, i):
    q = d.quotes.get(i)
    at = d.jobs[i]['release']//MIN
    return q if q and q['known_min'] <= at <= q['expires_min'] else None


class State:
    def __init__(self, d):
        self.cfg = d.cfg
        self.arc = lambda a, b: d.arcs[a, b]
        self.now = 0
        self.trucks = [Truck(v) for v in sorted(d.fleet)]
        self.known = {i: d.jobs[i] for i in sorted(d.jobs) if not d.jobs[i]['release']}
        self.pending = set(self.known)
        self.canceled = set()
        self.started = set()
        self.plan = [[[], d.fleet[t.van].copy()] if d.fleet[t.van] else [[]] for t in self.trucks]
        self.results = {i: dict(action='internal', van=t.van) for t in self.trucks for i in d.fleet[t.van]}
        self.slots = self.cfg['courier_slots']
        self.schedule = self.verify(self.plan, set(), [d.sources['fleet', t.van]+':initial_manifest' for t in self.trucks])

    def load(self, ids):
        return sum(self.known[i]['qty'] for i in ids)

    def verify(self, plan, admitted, locations=None):
        """Reconstruct earliest legal future actions independently of Rust."""
        check(len(plan) == len(self.trucks), 'plan', 'wrong fleet')
        remaining = self.pending | admitted
        schedule = []
        for idx, (t, trips) in enumerate(zip(self.trucks, plan)):
            where = locations[idx] if locations else 'decision:plan'
            check(trips and set(trips[0]) == set(t.onboard)-self.canceled, where, 'illegal transfer or pickup')
            check(self.load(t.onboard) <= self.cfg['capacity'], where, 'physical overload')
            actions = []
            prev, clock = t.node, max(self.now, t.ready)
            reload_ms = self.cfg['reload_min']*MIN
            if t.lock == 'travel' and prev == DEPOT:
                actions.append(('unload', clock, clock, None))
                clock += reload_ms
            for k, trip in enumerate(trips):
                if k == 0 and prev == DEPOT:
                    check(not trip, where, 'live cargo at depot')
                    continue
                if k:
                    check(trip and all(i in self.known for i in trip), where, 'empty trip or unknown order')
                    check(self.load(trip) <= self.cfg['capacity'], where, 'trip overload')
                    actions.append(('load', clock, clock, trip.copy()))
                for i in trip+[DEPOT]:
                    if i != DEPOT:
                        check(i in remaining, where, 'unexpected, duplicate or canceled service')
                        remaining.remove(i)
                    if i != prev:
                        duration, _ = self.arc(prev, i)
                        actions.append(('travel', clock, clock+duration, (prev, i)))
                        clock += duration
                    prev = i
                    if i == DEPOT:
                        check(clock <= self.cfg['shift_min']*MIN, where, 'return after shift')
                        actions.append(('unload', clock, clock, None))
                        clock += reload_ms
                    else:
                        j = self.known[i]
                        clock = max(clock, j['open'])
                        check(j['release'] <= self.now and clock <= j['due'], where, 'unreleased or late service')
                        actions.append(('service', clock, clock+j['service'], i))
                        clock += j['service']
            schedule.append(actions)
        check(not remaining, 'decision:plan', 'missing promised work')
        return schedule

    def advance(self, now):
        # A started action is charged once and its endpoint reserved. Actions
        # starting exactly at the batch time precede that batch's revelations.
        for t, trips, actions in zip(self.trucks, self.plan, self.schedule, strict=True):
            if t.ready <= now:
                t.lock = None
            for action in actions:
                kind, start, end, data = action
                if start > now:
                    break
                t.log.append(action)
                if kind == 'load':
                    check(not t.onboard and not trips.pop(0) and trips[0] == data, 'execution', 'wrong custody')
                    t.onboard = data.copy()
                elif kind == 'travel':
                    check(t.node == data[0], 'execution', 'wrong origin')
                    t.node, t.ready = data[1], end
                elif kind == 'service':
                    check(trips[0].pop(0) == data and data in t.onboard, 'execution', 'service without cargo')
                    t.onboard.remove(data)
                    self.pending.remove(data)
                    self.started.add(data)
                    self.results[data].update(status='completed', start=start, van=t.van)
                    t.ready = end
                else:
                    check(set(t.onboard) <= self.canceled, 'execution', 'live freight unloaded')
                    t.onboard.clear()
                    t.ready = end+self.cfg['reload_min']*MIN
                t.lock = kind if end > now else None
        self.now = now

    def cancel(self, ids):
        for i in ids:
            r = self.results[i]
            if i in self.pending:
                self.pending.remove(i)
                self.canceled.add(i)
                r.update(status='canceled', start=None)
            elif r['action'] == 'external' and self.now < r['start']:
                r.update(status='canceled', start=None, fee=0, cancel_fee=r['quoted_cancel'])
            # In service, handed off or already unserved: no retroactive credit.
        for trips in self.plan:
            for trip in trips:
                trip[:] = [i for i in trip if i not in self.canceled]
            trips[1:] = [trip for trip in trips[1:] if trip]

    def fallback(self, d, i, allow):
        j = self.known[i]
        q = visible(d, i)
        reason = 'incumbent unserved'
        if allow:
            if not q:
                reason = 'no current quote'
            elif not q['eligible']:
                reason = 'not eligible'
            elif not self.slots:
                reason = 'slots exhausted'
            else:
                eta = max(self.now + q['eta_min']*MIN, j['open'])
                if eta <= j['due']:
                    self.slots -= 1
                    self.results[i] = dict(action='external', status='completed', start=eta, van='',
                                           fee=q['fee'], cancel_fee=0, quoted_cancel=q['cancel_fee'])
                    return
                reason = 'ETA beyond deadline'
        self.results[i] = dict(action='unserved', status='unserved', start=None, van='', reason=reason)

    def incumbent(self, d, new):
        plan = deepcopy(self.plan)
        accepted, declined, locations = [], [], []
        for idx, t in enumerate(self.trucks):
            trip = sorted((i for i in new if d.assignments[i][1] == t.van), key=lambda i: d.assignments[i][2])
            locations.append(d.sources['assignment', trip[0]]+':sequence' if trip else 'incumbent plan')
            if trip:
                plan[idx].append(trip)
                accepted.extend(trip)
        declined.extend(i for i in new if i not in accepted)
        return plan, accepted, declined, locations

    def batch(self, d, mode, at, event, seed, exe, saved):
        self.advance(at)
        self.cancel(event['cancel'])
        new = event['release']
        self.known.update((i, d.jobs[i]) for i in new)
        self.verify(self.plan, set())  # safe input even before entering native code
        before = links(self.plan, self.pending)
        locations = None
        if mode == 'incumbent':
            plan, a, r, locations = self.incumbent(d, new)
        elif saved is None:
            plan, a, r = road.decide(exe, mode, self, new, seed)
        else:
            plan, a, r = deepcopy(saved['plan']), saved['accepted'], saved['rejected']
        check(sorted(a+r) == sorted(new), 'decision', 'invalid admission partition')
        self.schedule = self.verify(plan, set(a), locations)
        after = links(plan, self.pending)
        changed = sorted(i for i in before if before[i] != after[i])
        self.plan = plan
        self.pending.update(a)
        for i in a:
            self.results[i] = dict(action='internal')
        for i, (idx, _) in links(plan, self.pending).items():
            self.results[i]['van'] = self.trucks[idx].van
        for i in new:
            if i in r:
                self.fallback(d, i, mode != 'incumbent' or d.assignments[i][0] == 'external')
        record = dict(at_ms=at, seed=seed, accepted=a, rejected=r, plan=deepcopy(plan), changed=changed,
                      actions={i: self.results[i]['action'] for i in new})
        if saved is not None:
            check(record == saved, 'decisions', 'saved decision drift')
        return record

    def audit_physical(self, d):
        """Second pass from the executed traces, not forecast leg totals."""
        served, activity = set(), {}
        canceled_at = {i: at for at, e in d.events.items() for i in e['cancel']}
        for truck in self.trucks:
            node, ready, departure, cargo = DEPOT, 0, None, set()
            mm = duty = 0
            for kind, start, end, data in truck.log:
                check(ready <= start <= end <= self.cfg['shift_min']*MIN, 'audit', 'overlap or late action')
                ready = end
                if kind == 'load':
                    check(node == DEPOT and departure is None and not cargo and self.load(data) <= self.cfg['capacity']
                          and all(d.jobs[i]['release'] <= start for i in data), 'audit', 'illegal loading')
                    cargo, departure = set(data), start
                elif kind == 'travel':
                    check(node == data[0] and end-start == d.arcs[data][0], 'audit', 'broken arc')
                    node = data[1]
                    mm += d.arcs[data][1]
                elif kind == 'service':
                    j = d.jobs[data]
                    check(data == node and data not in served and data in cargo and j['open'] <= start <= j['due']
                          and end-start == j['service'] and canceled_at.get(data, start) >= start,
                          'audit', 'invalid handoff')
                    cargo.remove(data)
                    served.add(data)
                else:
                    check(node == DEPOT and departure is not None and all(canceled_at[i] < start for i in cargo),
                          'audit', 'invalid return')
                    duty += start-departure
                    ready += self.cfg['reload_min']*MIN
                    departure, cargo = None, set()
            check(departure is None and not cargo and node == DEPOT, 'audit', 'incomplete trip')
            activity[truck.van] = dict(ms=duty, mm=mm)
        check(not self.pending and served == self.started and set(self.results) == set(d.jobs),
              'audit', 'order conservation failed')
        check(sum(r['action'] == 'external' for r in self.results.values()) == self.cfg['courier_slots']-self.slots,
              'audit', 'carrier capacity drift')
        return activity, served, canceled_at

    def audit(self, d):
        activity, served, canceled_at = self.audit_physical(d)
        for i, r in self.results.items():
            expected = 'canceled' if i in self.canceled else 'completed' if i in served else None
            if r['action'] == 'internal':
                check(expected and expected == r['status'], 'audit', 'internal status mismatch')
            elif r['action'] == 'external':
                q = visible(d, i)
                j = d.jobs[i]
                eta = max(j['open'], j['release']+q['eta_min']*MIN)
                canceled = canceled_at.get(i, eta) < eta
                check(q['eligible'] and eta <= j['due'] and r['status'] == ('canceled' if canceled else 'completed')
                      and (r['fee'], r['cancel_fee']) == ((0, q['cancel_fee']) if canceled else (q['fee'], 0)),
                      'audit', 'carrier ledger mismatch')
            else:
                check(r['status'] == 'unserved', 'audit', 'missing disposition')
        return activity


def simulate(d, mode, exe=None, saved=None):
    state = State(d)
    records = []
    if saved is not None:
        check(len(saved) == len(d.events), 'decisions', 'incomplete day')
    for k, (at, event) in enumerate(d.events.items()):
        records.append(state.batch(d, mode, at, event, d.cfg['seed']+104729*k, exe,
                                   None if saved is None else saved[k]))
    state.advance(d.cfg['shift_min']*MIN)
    activity = state.audit(d)
    return dict(jobs=state.results, activity=activity, decisions=records,
                executed={t.van: t.log for t in state.trucks}, changes=sum(len(x['changed']) for x in records))
