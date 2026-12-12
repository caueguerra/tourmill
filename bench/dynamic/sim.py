"""Independent physical simulator. No policy logic or hidden future in State."""
import copy
import hashlib
import json
import math
from pathlib import Path

EPS = 1e-9
ROOT = Path(__file__).resolve().parents[2]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def links(plan, old):
    result = {}
    for driver, trips in enumerate(plan):
        seq = [v for trip in trips for v in trip if v in old]
        for u, v in zip(seq, seq[1:] + [None]):
            result[u] = (driver, v)
    return result


def churn(before, after, old):
    a, b = links(before, old), links(after, old)
    require(set(a) == set(b) == old, 'broken promise')
    return sorted(v for v in a if a[v] != b[v])


class State:
    def __init__(self, initial):
        self.spec = initial['spec']
        self.jobs = {j['id']: j for j in initial['requests']}
        self.initial = set(self.jobs) - {0}
        self.now = 0
        self.pending = set(self.initial)
        self.accepted, self.rejected, self.canceled, self.completed = set(), set(), set(), set()
        self.new = set()
        self.plan = copy.deepcopy(initial['plan'])
        self.trucks = [dict(id=i, node=0, ready=0, onboard=[], lock=None)
                       for i in range(self.spec['fleet'])]
        self.log = [[] for _ in self.trucks]
        self.changes = 0
        self.schedule = self.check(self.plan, set())

    def check(self, plan, accepted):
        require(len(plan) == len(self.trucks), 'fleet')
        require(accepted <= self.new, 'unknown or unreleased admission')
        used = set()
        schedules = []
        for state, trips in zip(self.trucks, plan):
            require(trips and all(isinstance(t, list) for t in trips), 'missing truck or malformed trips')
            live = set(state['onboard']) - self.canceled
            require(set(trips[0]) == live, 'illegal pickup, transfer or dropped onboard delivery')
            t, prev = max(self.now, state['ready']), state['node']
            events = []
            if state['lock'] and state['lock'].get('dest') == 0:
                events.append(dict(kind='unload',start=t,end=t))
                t += self.spec['reload']
            for k, trip in enumerate(trips):
                if k == 0 and prev == 0:
                    require(not trip, 'onboard at depot')
                    continue
                if k:
                    require(prev == 0 and trip, 'reload outside depot or empty trip')
                    for v in trip:
                        require(v in self.jobs and self.jobs[v]['release'] <= self.now and
                                self.jobs[v]['release'] <= t, 'premature pickup')
                    events.append(dict(kind='load', start=t, end=t, manifest=list(trip)))
                cargo = trip if k else state['onboard']
                require(sum(self.jobs[v]['demand'] for v in cargo) <= self.spec['capacity'], 'overload')
                for v in trip + [0]:
                    require(type(v) is int and v in self.jobs, 'unknown ID')
                    if v != prev:
                        length = math.dist(self.jobs[prev]['xy'], self.jobs[v]['xy'])
                        events.append(dict(kind='travel', start=t, end=t+length, origin=prev, dest=v, distance=length))
                        t += length
                    prev = v
                    if v == 0:
                        require(t <= self.spec['close'] + EPS, 'late depot return')
                        events.append(dict(kind='unload', start=t, end=t))
                        t += self.spec['reload']
                        continue
                    require(v not in used and v not in self.canceled, 'duplicate or canceled service')
                    used.add(v)
                    job = self.jobs[v]
                    start = max(t, job['open'])
                    require(start <= job['due'] + EPS and start >= job['release'], 'window')
                    events.append(dict(kind='service', id=v, arrival=t, start=start, end=start+job['service']))
                    t = start + job['service']
                require(0 not in trip, 'embedded depot')
            schedules.append(events)
        require(used == self.pending | accepted, 'missing, extra or already served')
        return schedules

    def advance(self, now):
        require(now > self.now, 'nonchronological event')
        for truck, trips, events, log in zip(self.trucks, self.plan, self.schedule, self.log):
            # A started action was already charged and its endpoint reserved.
            lock = truck['lock']
            if lock and lock['end'] <= now:
                if lock['kind'] == 'service':
                    self.completed.add(lock['id'])
                truck['lock'] = None
            remaining = []
            for ev in events:
                if ev['start'] > now:
                    remaining.append(ev)
                    continue
                log.append(ev)
                kind = ev['kind']
                if kind == 'load':
                    require(not truck['onboard'] and not trips[0] and truck['node']==0, 'transfer')
                    truck['onboard'] = list(ev['manifest'])
                    trips.pop(0)
                    require(trips[0]==truck['onboard'], 'wrong departure manifest')
                elif kind == 'travel':
                    require(truck['node']==ev['origin'], 'broken leg')
                    truck['node'] = ev['dest']
                    truck['ready'] = ev['end']
                elif kind == 'service':
                    v = ev['id']
                    require(trips[0].pop(0)==v and v in truck['onboard'] and v in self.pending,'illegal service')
                    truck['onboard'].remove(v)
                    self.pending.remove(v)
                    truck['ready'] = ev['end']
                    if ev['end'] <= now:
                        self.completed.add(v)
                else:
                    require(set(truck['onboard']) <= self.canceled and truck['node']==0, 'unserved goods')
                    truck['onboard'] = []
                    truck['ready'] = ev['end'] + self.spec['reload']
                if ev['end'] > now:
                    truck['lock'] = ev
            events[:] = remaining
        self.now = now

    def reveal(self, batch):
        self.advance(batch['time'])
        effective = set(batch['cancel']) & self.pending
        self.canceled.update(effective)
        self.pending -= effective
        for trips in self.plan:
            for trip in trips:
                trip[:] = [v for v in trip if v not in effective]
            trips[1:] = [trip for trip in trips[1:] if trip]
        self.new = set()
        for j in batch['arrivals']:
            v = j['id']
            require(v not in self.jobs and j['release']==self.now, 'invalid release')
            self.jobs[v] = j
            self.new.add(v)
        # The current depot-bound leg cannot be redirected. At its end canceled
        # freight is unloaded and the reload clock starts, even across batches.
        self.schedule = self.check(self.plan, set())
        return sorted(effective)

    def snapshot(self):
        states = copy.deepcopy(self.trucks)
        for s in states:
            lock = s['lock']
            pos = self.jobs[s['node']]['xy']
            s['available'] = max(self.now, s['ready'])
            if lock and lock['kind']=='travel':
                a = self.jobs[lock['origin']]['xy']
                ratio = (self.now-lock['start'])/(lock['end']-lock['start'])
                pos = [u+(v-u)*ratio for u,v in zip(a,pos)]
                if lock['dest']==0:
                    s['available'] = lock['end']+self.spec['reload']
            s['xy'] = pos
            s['load'] = sum(self.jobs[v]['demand'] for v in s['onboard'])
        return states

    def decide(self, plan, accepted, rejected):
        require(len(set(accepted+rejected)) == len(accepted)+len(rejected) and
                set(accepted+rejected)==self.new, 'missing or duplicate decision')
        events = self.check(plan, set(accepted))
        changed = churn(self.plan, plan, self.pending)
        self.changes += len(changed)
        self.accepted.update(accepted)
        self.rejected.update(rejected)
        self.pending.update(accepted)
        self.new.clear()
        self.plan, self.schedule = plan, events
        return changed

    def finish(self):
        self.advance(self.spec['close']+1)
        require(not self.pending and not self.new and not any(self.schedule), 'incomplete day')
        require(self.completed.isdisjoint(self.canceled) and
                self.completed | self.canceled == self.initial | self.accepted, 'service accounting')
        require(self.accepted | self.rejected == set(self.jobs)-self.initial-{0}, 'offer accounting')
        for truck in self.trucks:
            require(not truck['onboard'] and truck['node']==0 and not truck['lock'], 'unfinished truck')
        return dict(requests_offered=len(self.accepted)+len(self.rejected),accepted=len(self.accepted),
                    rejected=len(self.rejected),completed=len(self.completed & self.accepted),
                    canceled_after_accept=len(self.canceled & self.accepted),
                    initial_completed=len(self.completed & self.initial),initial_canceled=len(self.canceled & self.initial),
                    disrupted_stops=self.changes,active_vehicles=sum(bool(x) for x in self.log),
                    distance=math.fsum(e['distance'] for log in self.log for e in log if e['kind']=='travel'))
