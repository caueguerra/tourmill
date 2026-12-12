"""Hand-calculated synthetic fleet checks; only the isolated release executables."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import economic
import fleet
import fleet_cost as cost
import fleet_example
import fleet_report
import terms
from inputs import HERE, MIN, KM, Invalid, load


class Fleet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binaries = economic.build()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/'book'
        fleet_example.generate(self.src, count=1)
        self.d = load(self.src, fleet=True)[1][0]

    def replay(self, d, mode='candidate', size='current', pct=100):
        arm = economic.scenario(d, size, pct)
        run, steps = economic.simulate(arm, mode, self.binaries)
        return cost.price(arm, run), steps

    def optional(self):
        folder = self.root/'offers'
        fleet_example.generate(folder, True, 1)
        return load(folder, fleet=True)[1][0]

    def test_paid_van_profit_loss_and_idle(self):
        # 6 km x 50c = 300c/trip. Morning trip common; B pays 3400c outside.
        old, _ = self.replay(self.d)
        plus, _ = self.replay(self.d, size='plus')
        self.assertEqual(old['money']['variable'], 3700)
        self.assertEqual(plus['money']['scheduled'], 3100)
        pair = cost.pair(old, plus)
        self.assertEqual((pair['before'], pair['scheduled'], pair['on_use']), (3100,600,600))
        self.assertEqual(plus['activity'][terms.RESERVE]['last'], 17*MIN)
        self.assertEqual(plus['money']['labor'], 0)
        self.d.quotes['B']['fee'] = 1000
        a, _ = self.replay(self.d)
        b, _ = self.replay(self.d, size='plus')
        self.assertEqual(cost.pair(a,b)['scheduled'], -1800)
        self.d.quotes['B']['fee'] = 100
        a, _ = self.replay(self.d)
        b, _ = self.replay(self.d, size='plus')
        idle = cost.pair(a,b)
        self.assertEqual((idle['active'],idle['scheduled'],idle['on_use']), (0,-2500,0))
        self.assertIsNone(cost.combine([idle])['active_daily'])
        self.assertEqual(cost.combine([idle,pair])['daily'],1550)
        self.assertEqual(cost.combine([idle,pair])['active_daily'],3100)

    def test_native_dispatch_switch_and_immutable_bills(self):
        # Myopic threshold is 300 cents. 280 < 300 < 420. No optional revenue.
        d = self.d
        d.quotes['B']['fee'] = 350
        for pct, expected in [(80,'external'),(120,'internal')]:
            r, _ = self.replay(d, 'myopic', 'plus', pct)
            self.assertEqual(r['jobs']['B']['action'],expected)
        self.assertEqual(d.invoices['B']['fee'],3400)
        self.assertEqual(d.quotes['B']['fee'],350)
        # Candidate also charges busy time, so its own switch is higher.
        r1, steps = self.replay(d,'candidate','plus',80)
        r2, _ = self.replay(d,'candidate','plus',120)
        self.assertNotEqual(r1['jobs']['B']['action'], r2['jobs']['B']['action'])
        frozen = economic.scenario(d,'plus',120)
        r3, _ = economic.simulate(frozen,'candidate',saved=steps)
        self.assertEqual(r3['jobs']['B']['fee'],420)
        self.assertEqual(r3['jobs']['B']['action'],'external')
        self.assertEqual(self.replay(d,'road','plus',80)[0]['jobs']['B']['action'],'internal')

    def test_mandatory_not_declined_even_at_a_loss(self):
        # Locked vehicle cannot collect at release. Zero margin must not permit refusal.
        for policy in economic.POLICIES:
            r, steps = self.replay(self.d,policy)
            self.assertEqual(steps[0]['external'],['B'])
            self.assertEqual(steps[0]['plan'],[[['A']]])
            self.assertEqual(r['metrics']['unserved'],0)
            self.assertEqual(r['money']['optional_earned'],0)
        steps[0].update(external=[],refused=['B'])
        with self.assertRaisesRegex(Invalid,'mandatory decline'):
            economic.simulate(self.d,'candidate',saved=steps)

    def test_pickup_and_service_boundaries(self):
        # Quote pickup at 5, service at 10, full price 3400. No slot recycling.
        for at, expected in [(4,(0,0,'canceled')),(5,(0,3400,'canceled')),
                             (9,(0,3400,'canceled')),(10,(3400,0,'completed'))]:
            d = deepcopy(self.d)
            d.events[at*MIN] = dict(release=[],cancel=['B'])
            run, steps = self.replay(d)
            r=run['jobs']['B']
            self.assertEqual((r['fee'],r['cancel_fee'],r['status']),expected)
            self.assertEqual(steps[-1]['slots_before'],3)
            self.assertEqual(run['money']['committed_fees'],sum(expected[:2]))

    def test_daily_slots_not_replenished_and_failure_retained(self):
        d = self.d
        d.cfg['courier_slots'] = 1
        d.jobs['C'] = dict(d.jobs['B'],known=6*MIN,release=6*MIN,open=6*MIN,due=14*MIN)
        for node in ('DEPOT','A','B'):
            d.arcs[node,'C'] = (5*MIN,2*KM) if node == 'DEPOT' else (12*MIN,6*KM)
            d.arcs['C',node] = (7*MIN,4*KM) if node == 'DEPOT' else (12*MIN,6*KM)
        d.events[4*MIN] = dict(release=[],cancel=['B'])
        d.events[6*MIN] = dict(release=['C'],cancel=[])
        d.quotes['C'] = dict(d.quotes['B'], known_min=6, expires_min=7, pickup_min=7, start_min=12)
        run, steps = self.replay(d)
        self.assertEqual([s['slots_before'] for s in steps],[1,0,0])
        self.assertEqual(run['jobs']['C']['action'],'unserved')
        self.assertEqual(run['metrics']['unserved'],1)
        self.assertIn('insufficient daily slots',run['diagnostics'][0])
        self.assertFalse(cost.service_ok(run, run))
        self.assertEqual(run['money']['service_penalty'],8000)
        steps[-1].update(refused=[],external=['C'])
        with self.assertRaisesRegex(Invalid,'capacity exhausted'):
            economic.simulate(d,'candidate',saved=steps)

    def test_optional_book_and_service_veto(self):
        d = self.optional()
        r, _ = self.replay(d)
        self.assertEqual((r['metrics']['optional'],r['metrics']['low_done']), (1,1))
        self.assertEqual(r['money']['optional_earned'],1000)
        facts,inc,issues,_ = cost.baseline(d)
        self.assertFalse(issues)
        self.assertEqual(cost.price(d,inc)['money']['decline_penalty'],50)
        self.assertEqual(facts['jobs']['O']['status'],'declined')
        # O starts at 52 + 5 and the van returns at 66: 26 paid minutes = 780c.
        # Taking O on the van costs 1080c for 500c; decline costs 50c.
        d.jobs['O']['margin'] = 500
        d.quotes['O']['fee'] = 2500
        road, _ = self.replay(d,'road')
        myopic, _ = self.replay(d,'myopic')
        self.assertEqual(road['money']['labor'],780)
        self.assertGreater(myopic['money']['contribution'],road['money']['contribution'])
        self.assertEqual(myopic['metrics']['low_done'],0)
        self.assertFalse(cost.service_ok(road,myopic))
        self.assertFalse(cost.pair(road,myopic)['ok'])
        self.assertEqual(myopic['money']['contribution']-road['money']['contribution'],530)
        # The full memo must suppress profitability even when the revenue
        # improvement would otherwise outweigh the entire staffing charge.
        d.cfg['reserve'] = dict(vehicle=1, driver=1, overhead=0)
        d.assignments['O'] = ('internal','V1',1)
        d.outcomes['O'] = dict(status='completed',start=57*MIN,van='V1')
        d.activity['V1'] = dict(mm=12*KM,ms=28*MIN,last=66*MIN)
        d.controls['day'].update(completed=3,declined=0)
        item,_ = cost.evaluate(d,cost.baseline(d),self.binaries)
        summary = cost.summarize([item])
        self.assertFalse(item['issues'])
        self.assertIsNone(summary['headline'])
        self.assertIn('Service gate',summary['reason'])
        self.assertIsNone(summary['current_gain'])
        # Independent count is checked at load, not inferred from completions.
        path=self.root/'offers'/'controls.csv'
        path.write_text(path.read_text().replace(',1,1\n',',2,1\n'))
        self.assertTrue(load(path.parent,fleet=True)[1][0].gaps)
        path=self.root/'offers'/'offers.csv'
        path.write_text(path.read_text().replace(',1000,50',',,50'))
        with self.assertRaisesRegex(Invalid, 'margin'):
            load(path.parent,fleet=True)

    def test_unsupported_terms_and_unavailable_quote(self):
        path = self.src/'config.json'
        for key, value in [('version','replay-v1'), ('invoice_rule','service'), ('wage_rule','duty'),
                           ('slots_rule','per_batch'), ('currency','EUR'), ('cutoff_min',100000),
                           ('reserve',dict(driver=0,vehicle=100,overhead=1))]:
            path.write_text(json.dumps(dict(self.d.cfg,**{key:value})))
            with self.assertRaises(Invalid):
                load(self.src,fleet=True)
        for k,v in [('expires_min',2),('known_min',4),('capacity',1),('pickup_min',80),('start_min',8)]:
            d = deepcopy(self.d)
            d.quotes['B'][k]=v
            self.assertFalse(terms.feasible(d,'B'))
        self.d.quotes.clear()
        r, steps = self.replay(self.d)
        self.assertEqual(r['metrics']['unserved'],1)
        self.assertTrue(steps[0]['diagnostic'])
        self.assertTrue(r['diagnostics'])

    def test_unsupported_native_action_never_becomes_a_win(self):
        # A complete incumbent used a van. No available outside option:
        # the diagnostic insertion remains feasible but is not 6B evidence.
        d = self.d
        d.jobs['B']['due'] = 30*MIN
        d.quotes['B'] = dict(known_min=3, expires_min=4, eligible=0)
        d.assignments['B'] = ('internal','V1',1)
        d.outcomes['B'] = dict(status='completed',start=24*MIN,van='V1')
        d.invoices.clear()
        d.controls['day']['external_spend']=0
        d.activity['V1'] = dict(mm=12*KM,ms=28*MIN,last=33*MIN)
        item,_ = cost.evaluate(d,cost.baseline(d),self.binaries)
        s = cost.summarize([item])
        self.assertFalse(item['issues'])
        self.assertEqual(s['totals']['candidate']['metrics']['completed'],2)
        self.assertIsNone(s['headline'])
        self.assertIn('Unsupported',s['reason'])
        self.assertIsNone(s['current_gain'])

    def test_capacity_zero_does_not_reset_for_later_optional_offers(self):
        d = self.optional()
        d.cfg['courier_slots']=1
        d.jobs['O']['due']=59*MIN
        d.quotes['O']['fee']=1
        # Demand known at 52, incumbent already booked B. No more slots.
        result, steps=self.replay(d)
        self.assertEqual(steps[-1]['slots_before'],0)
        self.assertNotEqual(result['jobs']['O']['action'],'external')
        self.assertFalse(result['diagnostics'])

    def test_missing_bill_or_quote_suppresses_memo(self):
        (self.src/'invoices.csv').unlink()
        result = fleet.run(self.src,self.root/'missing')
        self.assertIsNone(result['summary']['headline'])
        self.assertIsNone(result['summary']['totals']['observed']['money'])
        self.assertIsNone(result['summary']['current_gain'])
        self.assertIn('Recommendation withheld', (self.root/'missing'/'report.html').read_text())
        (self.src/'quotes.csv').unlink()
        result = fleet.run(self.src,self.root/'noquote')
        self.assertIsNone(result['summary']['headline'])
        self.assertEqual(result['summary']['totals']['candidate']['metrics']['unserved'],1)
        self.assertTrue(result['summary']['totals']['candidate']['unsupported'])
        self.assertEqual(len(result['days']),1)

    def test_causality_and_directed_snapshot(self):
        original = self.optional()
        changed = deepcopy(original)
        changed.jobs['O'].update(margin=1,service=5*MIN)
        changed.quotes['O']['fee']=5000
        changed.events[65*MIN] = dict(cancel=['O'],release=[])
        changed.arcs['DEPOT','O'] = (6*MIN, 3*KM)
        changed.invoices['B']['fee']=20
        changed.outcomes.clear()
        wires = []
        for d in (original,changed):
            s=economic.MarketState(d)
            s.advance(3*MIN)
            s.known['B']=d.jobs['B']
            wire, ids=economic.payload(d,s,['B'],8701)
            self.assertEqual(ids,['DEPOT','A','B'])
            self.assertEqual(len(wire.split(b'\n',1)[1]),72)
            wires.append(wire)
        self.assertEqual(*wires)
        for mode in economic.POLICIES:
            self.assertEqual(*(self.replay(d,mode)[1][0] for d in (original,changed)))

    def test_remove_only_idle_van(self):
        d=self.d
        self.assertIsNone(economic.scenario(d,'minus'))
        d.fleet['V2']=[]
        d.activity['V2']=dict(mm=0,ms=0,last=0)
        d.sources['fleet','V2']='fleet.csv:3'
        self.assertEqual(economic.scenario(d,'minus').fleet,{'V1':['A']})
        self.assertEqual(self.replay(d,size='minus')[0]['metrics']['completed'],2)
        d.assignments['B']=('internal','V2',1)
        self.assertIsNone(economic.scenario(d,'minus'))

    def test_saved_decisions_and_exports(self):
        a,b=self.root/'a',self.root/'b'
        result=fleet.run(self.src,a)
        with patch('economic.build',side_effect=AssertionError('offline build')):
            fleet.run(self.src,b,a/'decisions.json')
        for name in ('orders.csv','days.csv','report.html','report.json','decisions.json'):
            self.assertEqual((a/name).read_bytes(),(b/name).read_bytes())
        result['days'][0]['issues'].append('<script>bad</script>')
        result['days'][0]['runs']['observed']['jobs']['A']['van']='=SUM(1)'
        out=self.root/'escaped';out.mkdir()
        fleet_report.export(result,out)
        self.assertIn('&lt;script&gt;', (out/'report.html').read_text())
        with (out/'orders.csv').open() as stream:
            self.assertTrue(next(csv.DictReader(stream))['van'].startswith("'="))
        saved=json.loads((a/'decisions.json').read_text())
        saved['days'][self.d.day]['candidate'][0]['external'].append('B')
        (a/'decisions.json').write_text(json.dumps(saved))
        with self.assertRaisesRegex(Invalid,'partition'):
            fleet.run(self.src,self.root/'bad',a/'decisions.json')

    def test_old_cli_does_not_require_economics(self):
        path = self.root/'v1'
        for command in (['example',path],['validate',path/'input'],
                        ['report',path/'input',path/'results/decisions.json',path/'check']):
            subprocess.run(['sh',HERE/'pilot',*command],check=True,capture_output=True)
        self.assertEqual((path/'results/report.html').read_bytes(),(path/'check/report.html').read_bytes())
        with self.assertRaisesRegex(Invalid, 'unsupported'):
            load(path/'input',fleet=True)
        with self.assertRaises(Invalid):
            load(self.src)


if __name__ == '__main__':
    unittest.main()
