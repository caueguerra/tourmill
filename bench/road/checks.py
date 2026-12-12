"""Contract checks; only synthetic fixtures, no prior episodes."""
import copy
import math
import struct
import unittest
from measure import WORK,ROOT,State,payload,decision,encode,materialize,table,DEV
from ledger import require

EXE=WORK/'build/release/road_dispatch'


def fixture():
    # A direct crossing is unavailable: outbound time 8min, return 20min.
    ms=[[0,480000,240000],[1200000,0,300000],[300000,180000,0]]
    mm=[[0,4000000,900000],[6000000,0,2000000],[1400000,500000,0]]
    jobs=[dict(id=i,vertex=i,xy=[x,0],release=0,open=0,due=50,service=1,demand=int(i!=0)) for i,x in enumerate([0,1,2])]
    return dict(spec=dict(fleet=2,capacity=2,close=55,reload=4,depot=0),requests=jobs,plan=[[[],[1]],[[],[2]]]),dict(ms=ms,mm=mm)


class Roads(unittest.TestCase):
    def test_direction_and_rank(self):
        s=State(*fixture());self.assertNotEqual(s.arc(0,1),s.arc(1,0))
        self.assertGreater(s.arc(0,1)[0],s.arc(0,2)[0]);self.assertLess(math.dist(s.jobs[0]['xy'],s.jobs[1]['xy']),math.dist(s.jobs[0]['xy'],s.jobs[2]['xy']))
        result=s.finish();self.assertEqual(result['meters'],12300);self.assertAlmostEqual(result['drive_seconds'],37*60)

    def test_return(self):
        initial,g=fixture();initial['spec']['close']=25
        with self.assertRaisesRegex(ValueError,'late return'):State(initial,g)

    def test_unreachable(self):
        initial,g=fixture();g['ms'][1][0]=None
        with self.assertRaisesRegex(ValueError,'unreachable'):State(initial,g)

    def test_canceled_leg(self):
        s=State(*fixture());s.reveal(dict(time=2,cancel=[1],arrivals=[]))
        self.assertEqual(s.snapshot()[0]['load'],1);self.assertEqual(s.snapshot()[0]['available'],8)
        with self.assertRaises(ValueError):s.decide([[[2]],[[]]],[],[])
        s.decide(s.plan,[],[]);s.reveal(dict(time=10,cancel=[],arrivals=[]))
        self.assertEqual(s.snapshot()[0]['available'],32);self.assertEqual(s.finish()['meters'],12300)

    def test_causality(self):
        day=materialize(DEV[0]);changed=copy.deepcopy(day);changed['events'][2]['arrivals'][0]['vertex']=0
        changed['events'][2]['time']+=1
        def run(obj):
            s=State(obj['initial'],table(DEV[0]['area']));out=[]
            for batch in obj['events'][:2]:
                s.reveal(batch);data=payload(s,211)
                self.assertEqual(len(data.split(b'\n',1)[1]),8*len(s.jobs)**2)
                p,a,r,_=decision(EXE,'policy',data);out.append((data,copy.deepcopy(p),a,r));s.decide(p,a,r)
            return out
        self.assertEqual(run(day),run(changed))

    def test_symmetric_parity(self):
        initial,g=fixture();initial['requests'][2]['xy']=[3,4]
        initial['requests'][1]['xy']=[3,0]
        initial['requests'][0]['xy']=[0,0]
        xy=[x['xy'] for x in initial['requests']]+[[6,0],[0,4],[0,8],[6,8]]
        # Use integer collinear points for exact unit parity, no quantization.
        xy=[[i*2,0] for i in range(len(xy))]
        for j in initial['requests']:j['xy']=xy[j['id']]
        for unit,mul in [('ms',60000),('mm',300000)]:g[unit]=[[int(math.dist(x,y)*mul) for y in xy] for x in xy]
        s=State(initial,g);s.reveal(dict(time=1,cancel=[],arrivals=[dict(id=i,vertex=i,xy=xy[i],open=4,due=32,release=1,service=2,demand=1) for i in range(3,7)]))
        for seed in [1,17,8003]:
            legacy=decision(ROOT/'target/release/dispatch','policy',encode(s,seed))
            adapted=decision(EXE,'wave5',payload(s,seed))
            self.assertEqual(legacy[:3],adapted[:3]);s.check(adapted[0],set(adapted[1]))

if __name__=='__main__':unittest.main()
