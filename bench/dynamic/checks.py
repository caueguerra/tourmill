import copy
import unittest
from run import DEV, ROOT, State, decision, encode, materialize, play
from sim import churn


def fixture():
    jobs=[dict(id=i,xy=[10*i,0],release=0,open=0,due=80,service=5,demand=2 if i else 0) for i in range(3)]
    return State(dict(requests=jobs,spec=dict(fleet=2,capacity=4,close=100,reload=6,depot=0),plan=[[[],[1,2]],[[]]]))


def batch(t,cancel=()):
    return dict(time=t,cancel=list(cancel),arrivals=[])


class Physics(unittest.TestCase):
    def test_commitment(self):
        state=fixture();state.reveal(batch(5,[1]))
        self.assertEqual(state.snapshot()[0]['xy'],[5,0]);self.assertEqual(state.snapshot()[0]['load'],4)
        self.assertEqual(state.snapshot()[0]['available'],10)
        self.assertEqual(state.plan,[[[2]],[[]]])
        with self.assertRaises(ValueError):state.decide([[[]],[[],[2]]],[],[])
        with self.assertRaises(ValueError):state.decide([[[]],[[]]],[],[])
        with self.assertRaises(ValueError):state.decide([[[2,2]],[[]]],[],[])
        state.decide(state.plan,[],[]);state.reveal(batch(22,[2]))
        self.assertEqual(state.canceled,{1});self.assertEqual(state.snapshot()[0]['load'],2)
        self.assertEqual(state.snapshot()[0]['lock']['kind'],'service')
        state.decide(state.plan,[],[]);state.reveal(batch(33));self.assertEqual(state.snapshot()[0]['available'],51)
        self.assertEqual(state.finish()['distance'],40)

    def test_canceled_leg_charged(self):
        state=fixture();state.reveal(batch(5,[1,2]));state.decide(state.plan,[],[])
        self.assertEqual(state.finish()['distance'],20)

    def test_new_cargo(self):
        state=fixture();b=batch(5,[1]);b['arrivals']=[dict(state.jobs[1],id=3,release=5)]
        state.reveal(b)
        with self.assertRaises(ValueError):state.decide([[[2,3]],[[]]],[3],[])
        with self.assertRaises(ValueError):state.decide(state.plan,[],[])
        with self.assertRaises(ValueError):state.decide([[[2]],[[],[4]]],[4],[3])
        state.jobs[3]['release']=10
        with self.assertRaises(ValueError):state.decide([[[2]],[[],[3]]],[3],[])
        state.jobs[3]['release']=5
        state.decide([[[2]],[[],[3]]],[3],[]);state.reveal(batch(6,[3]))
        self.assertEqual(state.finish()['canceled_after_accept'],1)

    def test_same_instant(self):
        state=fixture();self.assertEqual(state.reveal(batch(10,[1])),[])
        state.decide(state.plan,[],[]);self.assertEqual(state.reveal(batch(15,[1])),[])
        self.assertEqual(state.completed,{1});self.assertEqual(state.snapshot()[0]['lock']['dest'],2)

    def test_capacity_and_time(self):
        state=fixture();state.spec['capacity']=3
        with self.assertRaises(ValueError):state.check(state.plan,set())
        state.spec['capacity']=4;state.jobs[2]['due']=24
        with self.assertRaises(ValueError):state.check(state.plan,set())
        state.jobs[2]['due']=25;state.spec['close']=49
        with self.assertRaises(ValueError):state.check(state.plan,set())
        state.spec['close']=50;state.check(state.plan,set())

    def test_successors(self):
        old={1,2,3}
        self.assertEqual(churn([[[1,2,3]]],[[[1,7],[2,3]]],old),[])
        self.assertEqual(churn([[[1,2,3]],[[]]],[[[1,3]],[[2]]],old),[1,2])

    def test_no_future(self):
        day=materialize(DEV[0]);changed=copy.deepcopy(day)
        changed['events'][3]['arrivals'][0]['demand']+=4
        def replay(d):
            state=State(d['initial']);prefix=[]
            for b in d['events'][:3]:
                state.reveal(b);data=encode(state,1777)
                plan,a,r,_=decision(ROOT/'target/release/dispatch','policy',data)
                prefix.append((data,copy.deepcopy(plan),a,r));state.decide(plan,a,r)
            return prefix
        self.assertEqual(replay(day),replay(changed))

    def test_locked_return_survives_multiple_batches(self):
        state=fixture()
        state.reveal(batch(3,[1,2]));state.decide(state.plan,[],[])
        for now in (6,11,14,19,21,25):
            state.reveal(batch(now))
            truck=state.snapshot()[0]
            self.assertEqual(truck['load'],4 if now<20 else 0)
            if 10<now<20:
                self.assertEqual(truck['lock']['dest'],0)
                self.assertAlmostEqual(truck['xy'][0],20-now)
            if now>10:self.assertEqual(truck['available'],26)
            state.decide(state.plan,[],[])
        self.assertEqual(state.finish()['distance'],20)

    def test_rejection_is_permanent(self):
        state=fixture();b=batch(4);b['arrivals']=[dict(state.jobs[1],id=3,release=4)]
        state.reveal(b);state.decide(state.plan,[],[3]);self.assertEqual(state.reveal(batch(5,[3])),[])
        state.decide(state.plan,[],[]);stats=state.finish()
        self.assertEqual((stats['rejected'],stats['completed'],stats['canceled_after_accept']),(1,0,0))

    def test_fixture(self):
        path=ROOT/'replay/dispatch-v1.json'
        if path.exists():
            import json
            fixture=json.loads(path.read_text());row=next(r for r in DEV if r['id']==fixture['day'])
            self.assertEqual(play(row,fixture['seed'],record=fixture['decisions'],trace=True),fixture)
            from schema import check
            check(fixture)

if __name__=='__main__':unittest.main()
