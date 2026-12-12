"""Only fresh, fictional inputs. No evaluation scripts or stored research fixtures."""
import csv
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cli
import example
import ledger
import report
import road
from inputs import DEPOT, MIN, KM, Invalid, load
from simulation import State, simulate


class Pilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = road.build()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base/'input'
        example.generate(self.src, 1)
        self.day = load(self.src)[1][0]

    def test_profitable_recovery_and_loss(self):
        # Monday: 2 trips * (2+4) km, 28 min, $35.50 courier.
        # 600+560+3550=4710. Policy: 900+600+360+1350=3210.
        # Tuesday: B adds 10km ($5) and $4 labor for a $3.50 quote.
        example.generate(self.base/'two', 2)
        days = load(self.base/'two')[1]
        monday, tuesday = [ledger.evaluate(d, self.exe) for d in days]
        old, policy = (monday['runs'][m] for m in ('incumbent', 'policy'))
        self.assertEqual(old['costs']['base']['total'], 4710)
        self.assertEqual(policy['costs']['base']['total'], 3210)
        self.assertEqual(policy['metrics']['overtime_ms'], 12*MIN)
        self.assertEqual(monday['comparison']['recovered'], ['B'])
        self.assertEqual(monday['comparison']['net']['base'], 1500)
        self.assertEqual(tuesday['comparison']['net']['base'], -550)
        self.assertEqual(ledger.aggregate([monday, tuesday])['headline']['base'], 950)
        self.assertEqual(ledger.charge(5_000, 100, KM), 1)  # half cent rounds up
        for name in ledger.MODES:
            run = monday['runs'][name]
            self.assertEqual(set(run['jobs']), set(self.day.jobs))
            self.assertEqual(sum(run['metrics'][k] for k in ['completed','canceled','unserved']), 4)
            for costs in run['costs'].values():
                self.assertEqual(sum(costs[k] for k in ledger.COSTS), costs['total'])

    def test_binary_asymmetric_return_and_locks(self):
        # A starts at 5, service ends at 7. Return takes 7 not 5, reload 5;
        # earliest B handoff is 24. C cannot be collected in transit.
        for due, action in [(23, 'external'), (24, 'internal')]:
            self.day.jobs['B']['due'] = due*MIN
            for mode in ('insertion', 'policy'):
                r = simulate(self.day, mode, self.exe)
                self.assertEqual(r['jobs']['B']['action'], action)
                self.assertEqual(r['jobs']['C']['action'], 'external')
                self.assertEqual(r['decisions'][0]['plan'][0][0], ['A'])
                if due == 24:
                    self.assertEqual(r['jobs']['B']['start'], 24*MIN)
                    self.assertEqual(r['activity']['V1']['mm'], 18*KM)

    def test_canceled_inventory_and_locked_return(self):
        s = State(self.day)
        s.advance(2*MIN)
        s.cancel(['A'])
        self.assertEqual(s.load(s.trucks[0].onboard), 4)
        self.assertEqual(s.plan, [[[]]])
        self.assertEqual(s.trucks[0].lock, 'travel')
        s.known['B'] = self.day.jobs['B']
        with self.assertRaisesRegex(Invalid, 'transfer'):
            s.verify([[['B']]], {'B'})
        s.schedule = s.verify(s.plan, set())
        s.advance(6*MIN)
        self.assertEqual(s.trucks[0].node, DEPOT)
        self.assertEqual(s.load(s.trucks[0].onboard), 4)
        for at in (6, 9, 11):
            s.schedule = s.verify(s.plan, set())
            s.advance(at*MIN)
            self.assertEqual(s.trucks[0].ready, 12*MIN)
            self.assertEqual(road.decide(self.exe, 'policy', s, ['B'], 10)[1], ['B'])
            self.assertEqual(s.verify([[[], ['B']]], {'B'})[0][1][1], 17*MIN)
        s.schedule = s.verify(s.plan, set())
        s.advance(12*MIN)
        self.assertEqual(s.trucks[0].onboard, [])
        self.assertEqual(s.trucks[0].ready, 17*MIN)

    def test_service_handoff_tie_and_wait(self):
        for at in (5, 6, 7, 11):
            s = State(self.day)
            s.advance(at*MIN)
            s.cancel(['A'])
            self.assertEqual(s.results['A']['status'], 'completed')
            self.assertFalse(s.canceled)
            self.assertEqual(s.trucks[0].lock, 'service' if at < 7 else 'travel')
        self.day.jobs['A']['open'] = 10*MIN
        s = State(self.day)
        s.advance(8*MIN)
        s.cancel(['A'])
        self.assertEqual(s.results['A']['status'], 'canceled')
        self.assertEqual(s.verify(s.plan, set())[0][0][1], 8*MIN)

    def test_missing_future_ineligible_or_exhausted_quote(self):
        for change, reason in [('missing', 'no current quote'), ('future', 'no current quote'),
                               ('eligible', 'not eligible'), ('late', 'ETA beyond deadline'),
                               ('capacity', 'slots exhausted')]:
            d = deepcopy(self.day)
            if change == 'missing':
                del d.quotes['C']
            if change == 'future':
                d.quotes['C']['known_min'] = 5
            if change == 'eligible':
                d.quotes['C']['eligible'] = 0
            if change == 'late':
                d.quotes['C']['eta_min'] = 8
            if change == 'capacity':
                d.cfg['courier_slots'] = 0
            r = ledger.evaluate(d, self.exe)
            self.assertIsNone(ledger.aggregate([r])['headline'])
            job = r['runs']['policy']['jobs']['C']
            self.assertEqual((job['status'], job['reason'], job['penalty']), ('unserved', reason, 5000))
            self.assertIsNone(job.get('fee'))
        self.day.cfg['courier_slots'] = 1
        r = simulate(self.day, 'incumbent')
        self.assertEqual(r['jobs']['B']['fee'], 2200)
        self.assertEqual(r['jobs']['C']['reason'], 'slots exhausted')

    def test_courier_cancellation_not_double_charged(self):
        d = self.day
        d.events[6*MIN] = dict(cancel=['C'], release=[])
        d.events = dict(sorted(d.events.items()))
        r = simulate(d, 'incumbent')
        ledger.price(d, r)
        self.assertEqual(r['metrics']['external_spend'], 2400)
        self.assertEqual(r['jobs']['C']['fee'], 0)
        self.assertEqual(r['jobs']['C']['cancel_fee'], 200)

    def test_bad_evidence_gates_headline(self):
        for change in [lambda d: d.invoices.pop('C'), lambda d: d.invoices['B'].update(fee=99),
                       lambda d: d.outcomes.pop('D'), lambda d: d.assignments.pop('D'),
                       lambda d: d.controls.clear(), lambda d: d.activity.clear(),
                       lambda d: d.activity['V1'].update(mm=KM), lambda d: d.outcomes['C'].update(start=12*MIN)]:
            d = deepcopy(self.day)
            change(d)
            day = ledger.evaluate(d, self.exe)
            s = ledger.aggregate([day])
            self.assertGreater(s['issues'], 0)
            self.assertIsNone(s['headline'])
            self.assertIsNone(s['totals']['observed']['total'])
            if 'C' not in d.invoices:
                self.assertIsNone(s['totals']['observed']['metrics']['external_spend'])
        # An unpaid bill is not an incentive for the policy to take the order.
        self.day.invoices['B']['fee'] += 10000
        result = ledger.evaluate(self.day, self.exe)
        self.assertEqual(result['comparison']['net']['base'], 1500)
        self.assertIn('quote/invoice mismatch', ' '.join(result['issues']))

    def test_service_loss_blocks_even_lower_spend(self):
        # A carrier takes B. The recovered trip would instead delay D past
        # its new hard start. No courier quote for D. Zero penalty to expose
        # the service gate even when modeled costs are lower.
        d = self.day
        d.events[20*MIN] = d.events.pop(42*MIN)
        d.jobs['D'].update(known=20*MIN, release=20*MIN, open=20*MIN, due=26*MIN)
        d.outcomes['D']['start'] = 25*MIN
        d.cfg['rates']['base']['unserved'] = 0
        day = ledger.evaluate(d, self.exe)
        s = ledger.aggregate([day])
        self.assertFalse(day['issues'])
        self.assertGreater(s['net']['base'], 0)
        self.assertEqual(day['comparison']['service_losses'], ['D'])
        self.assertIsNone(s['headline'])

    def test_information_boundary(self):
        changed = deepcopy(self.day)
        changed.jobs['D']['service'] = 10*MIN
        changed.events[46*MIN] = dict(cancel=['D'], release=[])
        changed.arcs[DEPOT, 'D'] = (9*MIN, 19*KM)
        changed.invoices['B']['fee'] = 0
        changed.outcomes['C']['status'] = 'unserved'
        changed.quotes['C']['fee'] = 12
        prefixes = []
        for day in (self.day, changed):
            s = State(day)
            s.advance(3*MIN)
            s.known['B'] = day.jobs['B']
            payload, ids = road.encode(s, ['B'], 8671)
            prefixes.append(payload)
            self.assertEqual(ids, [DEPOT, 'A', 'B'])
            matrix = payload.split(b'\n', 1)[1]
            self.assertEqual(struct.unpack('<18I', matrix)[1:4], (300000, 300000, 420000))
        self.assertEqual(*prefixes)
        for mode in ('policy', 'insertion'):
            a, b = [simulate(d, mode, self.exe) for d in (self.day, changed)]
            self.assertEqual(a['decisions'][:2], b['decisions'][:2])

    def test_corrupt_manifests_and_wire_fail_closed(self):
        s = State(self.day)
        for plan in [[], [[[], ['A','A']]], [[[]]], [[[], ['B']]], [[[], []]]]:
            with self.assertRaises(Invalid):
                s.verify(plan, set())
        for raw in [b'', b'READY\n1234\nA 4\nR\n0 1 0\nEND', b'READY\n100000001\nA\nR\n0 1 0\nEND']:
            with self.assertRaises(Invalid):
                road.decode(raw, [DEPOT, 'A'], 1)

    def test_rejected_inputs_are_located_and_redacted(self):
        cases = [('events.csv', ',release,B', ',private-value,B', ':event'),
                 ('events.csv', ',4,release,C', ',2,release,C', ':at_min'),
                 ('orders.csv', ',0,12,4,2', ',13,12,4,2', ':due_min'),
                 ('orders.csv', ',B,3,3', ',A,3,3', ':id'),
                 ('orders.csv', ',B,3,3', ',B,4,3', ':known_min'),
                 ('orders.csv', ',B,3,3', ',=private-value,3,3', ':id'),
                 ('arcs.csv', ',300000,', ',4294967295,', ':time_ms'),
                 ('arcs.csv', ',300000,', ',0,', ':time_ms'),
                 ('fleet.csv', ',V1,A', ',V1,A|B', ':initial_manifest'),
                 ('assignments.csv', ',V1,1', ',V1,2', ':sequence'),
                 ('config.json', '"mm"', '"meters"', ':distance_unit')]
        for name, old, new, marker in cases:
            path = self.src/name
            original = path.read_text()
            self.assertIn(old, original)
            path.write_text(original.replace(old,new,1))
            with self.assertRaises(Invalid) as ctx:
                load(self.src)
            self.assertIn(marker, str(ctx.exception))
            self.assertNotIn('private-value', str(ctx.exception))
            path.write_text(original)
        p = self.src/'arcs.csv'
        p.write_text('\n'.join(p.read_text().splitlines()[:-1]))
        with self.assertRaisesRegex(Invalid, 'missing directed pair'):
            load(self.src)

    def test_missing_invoice_file_yields_quality_report(self):
        (self.src/'invoices.csv').unlink()
        result = cli.run(self.src, self.base/'quality')
        self.assertIsNone(result['hashes']['invoices.csv'])
        self.assertIsNone(result['summary']['headline'])
        self.assertIsNone(result['summary']['totals']['observed']['metrics']['external_spend'])
        page = (self.base/'quality'/'report.html').read_text()
        self.assertIn('Savings estimate withheld', page)
        self.assertIn('missing courier invoice', page)
        self.assertTrue(cli.validate(load(self.src)[1]))

    def test_manifest_integrity_and_no_reused_custody(self):
        d = self.day
        d.fleet['V2'] = []
        d.sources['fleet', 'V2'] = 'fleet.csv:3'
        s = State(d)
        s.advance(3*MIN)
        with self.assertRaisesRegex(Invalid, 'transfer'):
            s.verify([[[]], [[], ['A']]], set())
        d.fleet['V2'] = ['A']
        with self.assertRaises(Invalid):
            State(d)
        d.fleet.pop('V2')
        d.cfg['capacity'] = 3
        with self.assertRaisesRegex(Invalid, 'overload'):
            State(d)

    def test_tampered_decisions_fail_before_export(self):
        cli.run(self.src, self.base/'saved')
        path = self.base/'saved'/'decisions.json'
        obj = json.loads(path.read_text())
        obj['days'][self.day.day]['policy'][0]['plan'] = [[[], ['A', 'B']]]
        path.write_text(json.dumps(obj))
        with self.assertRaisesRegex(Invalid, 'transfer'):
            cli.run(self.src, self.base/'wrong', path)
        self.assertFalse((self.base/'wrong').exists())

    def test_rebuild_and_export_safety(self):
        first, second = self.base/'run', self.base/'again'
        data = cli.run(self.src, first)
        with patch('road.build', side_effect=AssertionError('unexpected engine')):
            cli.run(self.src, second, first/'decisions.json')
        for name in ['report.html', 'report.json', 'decisions.json', 'orders.csv']:
            self.assertEqual((first/name).read_bytes(), (second/name).read_bytes())
        page = (first/'report.html').read_text()
        self.assertIn(report.BANNER, page)
        self.assertIn('Net cost difference</span>', page)
        self.assertIn('<b>$15.00</b>', page)
        self.assertNotIn('https:', page)
        data['days'][0]['issues'].append('<script>unsafe</script>')
        self.assertIn('&lt;script&gt;', report.html(data))
        self.assertNotIn('<script>', report.html(data))
        for v in ['=cmd', '  +SUM(1)', '@x', '-1', '\tcall', '\rtest']:
            self.assertTrue(report.safe(v).startswith("'"))
        with (first/'orders.csv').open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[1]['recovered'], 'True')
        config = self.src/'config.json'
        cfg = json.loads(config.read_text())
        cfg['rates']['base']['per_km'] = 100
        config.write_text(json.dumps(cfg))
        result = cli.run(self.src, self.base/'repriced', first/'decisions.json')
        self.assertEqual(result['summary']['headline']['base'], 1200)
        cfg['capacity'] += 1
        config.write_text(json.dumps(cfg))
        with self.assertRaisesRegex(Invalid, 'mismatch'):
            cli.run(self.src, self.base/'drift', first/'decisions.json')


if __name__ == '__main__':
    unittest.main()
