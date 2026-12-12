"""Independent realized cash and custody oracle. Only executed actions incur costs."""
from collections import Counter
from scenarios import State, require, LOW


def rounded(value, denominator):
    require(type(value) is int and value >= 0, 'non-integer or negative charge')
    return (value + denominator//2)//denominator


def quote(job, now, spec, rates, roads):
    q=job['quote']
    if not job['eligible'] or not q:return False
    return (job['release']==now<=q['valid_until'] and q['fee']>0 and
            0<job['demand']<=q['capacity'] and now<=q['pickup']<=rates['cutoff'] and
            max(job['open'],q['pickup']+roads['ms'][0][job['vertex']]/60000)<=q['start']+1e-9 and
            q['start']<=job['due']+1e-9 and q['start']+job['service']<=spec['close']+1e-9)


def invoice(q,cancel):
    return q['fee'] if cancel is None or cancel>=q['pickup'] else 0


class Account:
    def __init__(self,day,roads):
        self.state=State(day['initial'],roads)
        self.rates=day['rates']
        self.actions={i:'initial' for i in self.state.initial}
        self.cancels={}
        self.churn=Counter()
        self.slots=0

    def reveal(self,batch):
        state=self.state
        for v in batch['cancel']:
            require(v in self.actions,'unknown cancellation')
            if self.actions[v]=='external' and batch['time']<state.jobs[v]['quote']['start']:
                self.cancels.setdefault(v,batch['time'])
        effective=state.reveal(batch)
        self.cancels.update({v:state.now for v in effective})
        self.slots=batch['slots']

    def apply(self,plan,internal,external,declined):
        state=self.state
        ids=internal+external+declined
        require(all(type(x) is int for x in ids) and len(ids)==len(set(ids)) and set(ids)==state.new,'three-way partition')
        require(len(external)<=self.slots,'batch capacity')
        for v in declined:require(not state.jobs[v]['mandatory'],'mandatory decline')
        for v in external:require(quote(state.jobs[v],state.now,state.spec,self.rates,state.table),'invalid quote')
        # The road ledger's rejected set means not assigned to an internal truck.
        # External service is never put on a truck and is accounted separately.
        changed=state.decide(plan,internal,external+declined)
        for kind,group in [('internal',internal),('external',external),('decline',declined)]:
            for v in group:
                require(v not in self.actions,'duplicate booking');self.actions[v]=kind
        self.churn.update(changed)
        return changed

    def finish(self):
        s=self.state;physical=s.finish();rates=self.rates
        require(set(self.actions)==set(s.jobs)-{0} and sum(self.churn.values())==s.changes,'missing jobs or changes')
        trucks=[];jobs=[];deliveries={}
        for i,log in enumerate(s.log):
            mm=0;end=0
            for e in log:
                if e['kind']=='travel':
                    a,b=s.jobs[e['origin']]['vertex'],s.jobs[e['dest']]['vertex']
                    mm+=s.table['mm'][a][b]
                elif e['kind']=='service':deliveries[e['id']]=(i,e['start'],e['end'])
                elif e['kind']=='unload':end=round(e['end']*60000)
            paid=max(0,end-rates['sunk_until']*60000)
            trucks.append(dict(driver=i,mm=mm,last_return_ms=end,paid_ms=paid,
                               vehicle=rounded(mm*rates['km'],1_000_000),labor=rounded(paid*rates['hour'],3_600_000)))
        require(sum(t['mm'] for t in trucks)==round(physical['meters']*1000),'road cost disagreement')
        for v,action in sorted(self.actions.items()):
            j=s.jobs[v];cancel=self.cancels.get(v);done=False;fee=penalty=0;driver=start=end=pickup=None
            if action=='external':
                q=j['quote'];fee=invoice(q,cancel);done=cancel is None
                if fee:pickup=q['pickup']
                if done:start=q['start'];end=start+j['service']
            elif action=='decline':penalty=j['penalty']
            else:
                done=v in s.completed
                require(done==(v in deliveries) and done==(cancel is None),'internal completion')
                if done:driver,start,end=deliveries[v]
            require(not j.get('mandatory',False) or done or cancel is not None,'missed mandatory')
            require(done or action=='decline' or cancel is not None,'open order')
            earned=j['margin'] if done else 0;churn=self.churn[v]*rates['churn']
            jobs.append(dict(id=v,action=action,driver=driver,cancel=cancel,done=done,pickup=pickup,start=start,end=end,
                             earned=earned,fee=fee,penalty=penalty,changes=self.churn[v],disruption=churn,
                             net=earned-fee-penalty-churn))
        offers=[j for j in jobs if j['action']!='initial']
        low=[j for j in offers if s.jobs[j['id']]['margin']<=LOW]
        totals={k:sum(j[k] for j in jobs) for k in ('earned','fee','penalty','disruption')}
        totals.update({k:sum(t[k] for t in trucks) for k in ('vehicle','labor','paid_ms','mm')})
        totals['net']=totals['earned']-sum(totals[k] for k in ('fee','penalty','disruption','vehicle','labor'))
        require(totals['net']==sum(j['net'] for j in jobs)-sum(t['vehicle']+t['labor'] for t in trucks),'money conservation')
        def service(items):return sum(j['done'] for j in items)
        totals.update(offered=len(offers),internal=sum(j['done'] and j['action']=='internal' for j in offers),
                      external=sum(j['done'] and j['action']=='external' for j in offers),
                      rejected=sum(j['action']=='decline' for j in offers),canceled=sum(j['cancel'] is not None for j in offers),
                      completed=service(offers),low=len(low),low_completed=service(low),low_canceled=sum(j['cancel'] is not None for j in low),
                      mandatory=sum(s.jobs[j['id']]['mandatory'] for j in offers),changes=s.changes,
                      initial=sum(j['action']=='initial' and j['done'] for j in jobs))
        require(totals['completed']+totals['rejected']+totals['canceled']==len(offers) and
                totals['internal']+totals['external']==totals['completed'] and totals['internal']==physical['completed'],'order conservation')
        return dict(totals=totals,jobs=jobs,trucks=trucks)
