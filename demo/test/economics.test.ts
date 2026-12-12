import { test } from 'node:test'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import source from '../../report/wave6b/example.json' with { type: 'json' }
import {
  bill,
  invoice,
  quoted,
  readExample,
  readRuns,
  recorded,
  rounded,
  truckBill,
} from '../economics.ts'
import { defaults, econHash, inputs, readEconHash, times, type Inputs } from '../econ-settings.ts'
import { differences, snapshot, verdict } from '../econ-snapshot.ts'
import { playground } from '../server.ts'
import { latest } from '../solver.ts'

test('economic recording: independently reconstructed truck bills, jobs, service and exact cents', () => {
  assert.deepEqual(recorded.totals, source.ledger.totals)
  assert.deepEqual(recorded.trucks, source.ledger.trucks)
  assert.deepEqual(recorded.entries, source.ledger.jobs)
  assert.equal(recorded.totals.net, 103190)
  const { entries, trucks, orders } = recorded
  assert.equal(bill(entries, trucks, orders, defaults).net, 103190)
  const free = bill(entries, trucks, orders, { ...defaults, hour: 0, churn: 0 })
  assert.equal(free.net, 114303)
  assert.equal(free.completed, 74)
  assert.equal(free.fee, 2586)
  assert.equal(rounded(149, 100), 1)
  assert.equal(rounded(150, 100), 2)
  const rates = { km: 1, hour: 1, churn: 0 }
  const half = truckBill(500000, 165 * 60000 + 1800000, rates)
  assert.equal(half.vehicle, 1)
  assert.equal(half.labor, 1)
  assert.equal(2 * half.vehicle, 2)
  assert.equal(truckBill(1000000, 0, rates).vehicle, 1)
  assert.equal(truckBill(0, 165 * 60000, rates).paid_ms, 0)
})

test('no courier option invented, eligibility checks travel and window, full invoice at handoff', () => {
  const j = recorded.orders[128],
    q = quoted(j, 100)!
  assert.equal(q.fee, 1284)
  assert.equal(quoted(j, 50)?.fee, 642)
  assert.equal(quoted(recorded.orders[129], 50), null)
  assert.equal(quoted(recorded.orders[107], 50), null)
  assert.equal(quoted({ ...j, quote: { ...q, valid_until: 158 } }, 100), null)
  assert.equal(quoted({ ...j, quote: { ...q, pickup: 228 } }, 100), null)
  assert.equal(invoice(q, q.pickup - 1), 0)
  assert.equal(invoice(q, q.pickup), 1284)
  assert.equal(invoice(q, q.pickup + 1), 1284)
})

test('minute 159 respects pending boundary, commitments, cancellations and release partitions', () => {
  const pre = snapshot(recorded, 159, true),
    post = snapshot(recorded, 159, false)
  assert.equal(pre.used, undefined)
  assert.equal(pre.ms, undefined)
  assert.equal(pre.slots, 3)
  assert.ok(pre.arrivals.every((a) => a.action === undefined))
  assert.ok(!pre.plan.flat(2).includes(125))
  assert.ok(pre.vans[3].cargo.includes(119) && !pre.plan.flat(2).includes(119))
  assert.equal(pre.vans[1].cargo.length, 0)
  assert.equal(post.vans[1].cargo.length, 7)
  assert.equal(post.arrivals.find((a) => a.job.id === 128)?.action, 'Courier')
  assert.equal(verdict(recorded, 130), 'Declined')
  assert.equal(post.used, 1)
  assert.equal(post.ms, 4.539583)
  for (const time of times.slice(0, -1)) {
    const s = snapshot(recorded, time, true)
    assert.ok([...s.locations.values()].every((j) => j.release <= time))
    assert.doesNotMatch(JSON.stringify(s), /"(done|cancel|ledger|totals|earned|changed|net)":/)
  }
})

test('fixture validation rejects forged money, illegal partitions, unquoted courier and mandatory declines', () => {
  for (const mutate of [
    (s: typeof source) => s.seed++,
    (s: typeof source) => s.ledger.jobs[127].fee++,
    (s: typeof source) => (s.ledger.totals.net += 0.01),
    (s: typeof source) => s.ledger.trucks[0].labor++,
    (s: typeof source) => (s.episode.events[7].arrivals[3].quote = null),
    (s: typeof source) => s.decisions[7].internal.push(128),
    (s: typeof source) => s.decisions[7].declined.push(s.decisions[7].external.pop()!),
    (s: typeof source) => {
      s.decisions[7].external.push(129)
      s.decisions[7].internal = s.decisions[7].internal.filter((id) => id !== 129)
    },
    (s: typeof source) => s.decisions[7].plan[1][1].push(128),
    (s: typeof source) => (s.episode.events[7].slots = 1),
    (s: typeof source) => (s.episode.events[7].arrivals[0].margin = 1.5),
    (s: typeof source) => (s.executed[0][1].distance = 0),
  ]) {
    const copy = structuredClone(source)
    mutate(copy)
    assert.throws(() => readExample(copy))
  }
})

test('versioned economics links bind only known settings, day and valid clock states', () => {
  const s = {
    page: 'rerun' as const,
    time: 159,
    pending: true,
    settings: { ...defaults, percent: 50, against: 'road' as const },
  }
  const hash = econHash(s)
  assert.deepEqual(readEconHash(hash), s)
  for (const bad of [
    hash + '..',
    hash.replace('v1', 'v2'),
    hash.replace('159', '300'),
    hash.replace('159', '160'),
    hash.replace('dev-04', 'dev-01'),
    hash.replace('candidate', 'probe'),
    hash.replace('50.65', '0.65'),
    hash.replace('rerun', 'reprice'),
  ])
    assert.throws(() => readEconHash(bad))
  for (const patch of [
    { policy: 'constructor' },
    { against: '../bad' },
    { percent: 0 },
    { hour: 15001 },
    { km: 0.5 },
    { churn: -1 },
    { extra: true },
    { percent: '50' },
  ])
    assert.throws(() => inputs({ ...defaults, ...patch }))
})

async function endpoint(enabled = true) {
  const server = (enabled ? playground() : playground(false)).listen(0, '127.0.0.1')
  await once(server, 'listening')
  const address = server.address()
  assert.ok(address && typeof address !== 'string')
  const origin = `http://127.0.0.1:${address.port}`
  const post = (s: unknown, signal?: AbortSignal, from = origin) =>
    fetch(origin + '/solve/economics', {
      method: 'POST',
      headers: { origin: from, 'Content-Type': 'application/json' },
      body: JSON.stringify(s),
      signal,
    })
  return { server, post }
}
test('native endpoint: invalid inputs, cancellation, real quote change and same-policy control', async (t) => {
  const { server, post } = await endpoint()
  t.after(() => server.close())
  assert.equal((await post(defaults, undefined, 'https://invalid.example')).status, 403)
  for (const patch of [
    { percent: 301 },
    { policy: 'candidate;ls' },
    { fixture: 'other' },
    { path: '../data' },
    { km: null },
  ])
    assert.equal((await post({ ...defaults, ...patch })).status, 400)
  const send = async (s: Inputs, signal?: AbortSignal) => {
    const response = await post(s, signal)
    const text = await response.text()
    assert.equal(response.status, 200, text.slice(0, 160))
    return readRuns(JSON.parse(text), s)
  }
  const job = latest(),
    results: number[] = []
  const stale = job.run(
    (signal) => send({ ...defaults, against: 'road' }, signal),
    (v) => results.push(v.day.totals.net),
    assert.fail,
  )
  await new Promise((r) => setTimeout(r, 30))
  job.cancel()
  await stale
  assert.deepEqual(results, [])
  const { base: baseline, day: normal } = await send(defaults)
  assert.deepEqual(normal.totals, baseline.totals)
  assert.deepEqual(differences(baseline, normal), [])
  const { base, day } = await send({ ...defaults, percent: 50 })
  assert.equal(day.settings.percent, 50)
  assert.ok(differences(base, day).length > 0)
  assert.ok(day.entries.some((j) => j.fee > 0 && j.fee === quoted(day.orders[j.id], 50)?.fee))
  assert.ok(day.entries.filter((e) => e.action === 'external').every((e) => day.orders[e.id].eligible))
  const control = await send({ ...defaults, policy: 'myopic', against: 'myopic' })
  assert.notEqual(control.day, control.base)
  assert.deepEqual(control.day.totals, control.base.totals)
  assert.deepEqual(differences(control.day, control.base), [])
  const policies = await send({ ...defaults, against: 'road', percent: 125, hour: 0, churn: 0 })
  assert.equal(policies.base.settings.percent, 125)
  assert.equal(policies.day.settings.percent, 125)
  assert.equal(policies.base.totals.labor, 0)
  assert.equal(policies.day.totals.disruption, 0)
})
test('unavailable engine disables simulation but not local ledger', async (t) => {
  const { server, post } = await endpoint(false)
  t.after(() => server.close())
  assert.equal((await post(defaults)).status, 503)
  assert.equal(recorded.totals.net, 103190)
})
