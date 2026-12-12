import unittest
import copy
from score import WORK, DEV, Account, table, materialize, payload, flags, paired, cents, transport, FLOORS
from measure import load, segment
from design import VIEWS
decide=transport.decide
from oracle import rounded, invoice


def tiny(margin=600,must=False):
    roads=dict(ms=[[0,60000],[120000,0]],mm=[[0,1000000],[2000000,0]])
    depot=dict(id=0,vertex=0,xy=[0,0],release=0,open=0,due=30,service=0,demand=0)
    initial=dict(spec=dict(fleet=1,capacity=2,close=30,reload=5,depot=0),requests=[depot],plan=[[[]]])
    j=dict(id=1,vertex=1,xy=[0,1],release=2,open=5,due=12,service=1,demand=1,margin=margin,
           penalty=20,eligible=True,mandatory=must,quote=dict(fee=400,valid_until=2,pickup=4,start=5,capacity=1))
    ac=Account(dict(initial=initial,rates=dict(km=50,hour=3600,sunk_until=5,churn=50,cutoff=5)),roads)
    ac.reveal(dict(time=2,arrivals=[j],cancel=[],slots=1));return ac


def close(ac,action,cancel=None):
    ac.apply([[[],[1]]] if action=='internal' else [[[]]],*[([1] if action==name else []) for name in ('internal','external','decline')])
    if cancel is not None:
        ac.reveal(dict(time=cancel,arrivals=[],cancel=[1],slots=1));ac.apply(ac.state.plan,[],[],[])
    return ac.finish()['totals']


class Tests(unittest.TestCase):
    def test_enumeration(self):
        # Internal arrives 3, waits to 5, serves to 6, returns 8: 3 paid
        # minutes and 3 km. All alternatives have independently known cash.
        for margin in (0,100,380,600):
            vals=[close(tiny(margin),a)['net'] for a in ('internal','external','decline')]
            self.assertEqual(vals,[margin-330,margin-400,-20])
        self.assertEqual(rounded(49,100),0);self.assertEqual(rounded(50,100),1)

    def test_cancel(self):
        for time,net in [(3,0),(4,-400),(4.5,-400),(5,200)]:
            self.assertEqual(close(tiny(),'external',time)['net'],net)
        self.assertEqual(close(tiny(),'internal',3)['earned'],0)

    def test_recourselimits(self):
        with self.assertRaises(ValueError):close(tiny(must=True),'decline')
        ac=tiny();ac.slots=0
        with self.assertRaises(ValueError):close(ac,'external')
        for k,v in [('capacity',0),('pickup',7),('valid_until',1),('start',4),('start',13),('fee',0)]:
            ac=tiny();ac.state.jobs[1]['quote'][k]=v
            with self.assertRaises(ValueError):close(ac,'external')
        with self.assertRaises(ValueError):tiny().apply([[[]]],[1],[1],[])
        with self.assertRaises(ValueError):tiny().apply([[[]]],[],[],[])
        ac=tiny();ac.state.jobs[1]['due']=2
        with self.assertRaises(ValueError):close(ac,'internal')

    def test_onboard(self):
        ac=tiny();ac.apply([[[],[1]]],[1],[],[])
        ac.reveal(dict(time=2.5,cancel=[],arrivals=[],slots=1))
        with self.assertRaises(ValueError):ac.apply([[[],[1]]],[],[],[])

    def test_decision(self):
        binary=WORK/'release/service_dispatch'
        for margin,must,expected in [(0,False,'declined'),(600,False,'internal'),(0,True,'internal')]:
            ac=tiny(margin,must);step=decide(binary,'myopic',payload(ac,3))
            self.assertEqual(step[expected],[1])

    def test_causal(self):
        row=DEV[0];obj=materialize(row);alt=copy.deepcopy(obj)
        alt['events'][2]['arrivals'][0]['margin']+=20000;alt['events'][2]['cancel']=[]
        alt['events'][2]['arrivals'][0]['vertex']=0
        def prefix(day):
            ac=Account(day,table(row['area']));out=[]
            for b in day['events'][:2]:
                ac.reveal(b);data=payload(ac,91);step=decide(WORK/'release/service_dispatch','candidate',data);step.pop('ms')
                out.append((data,copy.deepcopy(step)));ac.apply(**step)
            return out
        self.assertEqual(prefix(obj),prefix(alt))

    def test_sign_and_minimum(self):
        a=dict(net=100,earned=800,fee=100,vehicle=200,penalty=100,labor=200,disruption=100)
        b=dict(a,net=120,earned=700,labor=80)
        self.assertEqual(cents(a),(100,200,300,400))
        self.assertEqual([y-x for x,y in zip(cents(a),cents(b))],[20,20,-100,-100])

    def test_reference(self):
        keep=[x for x in segment() if x['status']=='keep']
        base=WORK/str(keep[0]['run'] if keep else 351+len(segment()))
        road=load(base/'road.json')
        same=paired(road,road,DEV)
        self.assertFalse(same['flags'])
        self.assertEqual([same['metrics'][v] for v in (*VIEWS,'robust_lift_usd_day')],[0]*5)
        with self.assertRaises(ValueError):paired(road[:-1],road,DEV)
        x=same['metrics']
        self.assertTrue(flags(dict(x,completed=x['completed']-1),x))
        for name,minimum in dict(FLOORS,low=0.6).items():
            k=name+'_service'
            self.assertFalse(flags(dict(x,**{k:x[k]-0.01}),x))
            self.assertTrue(flags(dict(x,**{k:x[k]-0.0101}),x))
            bad=dict(x,**{k:minimum-.001});self.assertTrue(flags(bad,bad))

    def test_mandatory_handoff(self):
        t=close(tiny(must=True),'external',4)
        self.assertEqual((t['mandatory'],t['canceled'],t['fee'],t['earned']),(1,1,400,0))

if __name__=='__main__':unittest.main()
