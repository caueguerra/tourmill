"""Road clock and cost oracle. Inherit Wave 5's unchanged lock/cargo ledger."""
import sys
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'bench/dynamic'))
from sim import State as Ledger, require, sha, digest, EPS


class State(Ledger):
    def __init__(self,initial,table):
        self.table=table
        super().__init__(initial)

    def arc(self,a,b):
        i,j=self.jobs[a]['vertex'],self.jobs[b]['vertex']
        ms,mm=self.table['ms'][i][j],self.table['mm'][i][j]
        require(ms is not None and mm is not None and (i==j or min(ms,mm)>0),'unreachable')
        return ms/60000,mm/1000

    def check(self,plan,accepted):
        require(len(plan)==len(self.trucks) and accepted<=self.new,'fleet or admission')
        used=set();out=[]
        for truck,trips in zip(self.trucks,plan):
            require(trips and set(trips[0])==set(truck['onboard'])-self.canceled,'manifest changed')
            t=max(self.now,truck['ready']);u=truck['node'];events=[]
            if truck['lock'] and truck['lock'].get('dest')==0:
                events.append(dict(kind='unload',start=t,end=t));t+=self.spec['reload']
            for k,r in enumerate(trips):
                require(all(type(v) is int and v>0 and v in self.jobs for v in r),'unknown stop')
                if k==0 and u==0:
                    require(not r,'pickup without depot departure');continue
                if k:
                    require(r and u==0 and all(self.jobs[v]['release']<=self.now<=t for v in r),'pickup')
                    events.append(dict(kind='load',start=t,end=t,manifest=list(r)))
                cargo=r if k else truck['onboard']
                require(sum(self.jobs[v]['demand'] for v in cargo)<=self.spec['capacity'],'capacity')
                for v in r+[0]:
                    if u!=v:
                        dt,meters=self.arc(u,v)
                        events.append(dict(kind='travel',start=t,end=t+dt,origin=u,dest=v,distance=meters))
                        t+=dt
                    u=v
                    if v==0:
                        require(t<=self.spec['close']+EPS,'late return')
                        events.append(dict(kind='unload',start=t,end=t));t+=self.spec['reload'];continue
                    require(v not in used and v not in self.canceled,'duplicate or canceled')
                    used.add(v);job=self.jobs[v];start=max(t,job['open'])
                    require(job['release']<=start<=job['due']+EPS,'service window')
                    events.append(dict(kind='service',id=v,arrival=t,start=start,end=start+job['service']))
                    t=start+job['service']
            out.append(events)
        require(used==self.pending|accepted,'broken promise');return out

    def snapshot(self):
        states=super().snapshot()
        # Never use straight-line interpolation as a road position. Vehicle
        # position in the replay is resolved along the timed road polyline.
        for t in states:
            if t['lock'] and t['lock']['kind']=='travel':t['xy']=None
        return states

    def finish(self):
        stats=super().finish();stats['meters']=stats.pop('distance')
        stats['drive_seconds']=60*math.fsum(e['end']-e['start'] for log in self.log for e in log if e['kind']=='travel')
        wait=0.
        for log in self.log:
            prev=0.;at_depot=True
            for e in log:
                if not at_depot:wait+=max(0,e['start']-prev)
                if e['kind']=='travel':at_depot=e['dest']==0
                prev=e['end']
        stats['wait_seconds']=60*wait
        return stats
