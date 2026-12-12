import { test } from 'node:test'
import assert from 'node:assert/strict'
import fixture from '../../replay/dispatch-v1.json' with { type: 'json' }
import { length, readRecording, type Recording } from '../recording.ts'
import { dispatchHash, opening, place, readCursor, reconcile, replay, type Cursor } from '../replay.ts'

const day = readRecording(fixture)
const at = (time: number, view: Cursor['view'] = 'revised') => replay(day, { time, view })

test('start uses only known initial work; final actual deliveries and all totals reconcile', () => {
  const start = at(0),
    end = at(day.initial.spec.close)
  assert.equal(start.jobs.size, 49)
  assert.equal(start.batch, undefined)
  assert.equal(start.stats.requests_offered, 0)
  assert.equal(start.completed.size, 0)
  assert.equal(start.stats.distance, 0)
  assert.deepEqual(
    start.trucks.map((t) => t.remaining),
    day.initial.plan.map((trips) => trips.flat()),
  )
  assert.deepEqual(
    [...end.completed.keys()].sort((a, b) => a - b),
    day.completed_ids,
  )
  assert.ok(
    end.trucks.every((t) => !t.lock && !t.onboard.length && !t.remaining.length && !t.queued.length),
  )
  const { distance, ...counts } = reconcile(day)
  assert.deepEqual({ ...counts, distance: day.stats.distance }, day.stats)
  assert.ok(Math.abs(distance - day.stats.distance) < 1e-8)
  assert.equal(end.stats.completed, 52)
  assert.equal(end.stats.initial_completed, 47)
  assert.throws(() => reconcile({ ...day, stats: { ...day.stats, rejected: 0 } }), /rejected/)
})

test('pending shows arrivals and post-cancellation input, but no current verdict, latency or future jobs', () => {
  const earlier = at(104.999),
    before = at(105, 'pending'),
    after = at(105),
    comparison = at(105, 'previous')
  assert.ok(!earlier.jobs.has(76))
  assert.ok(before.jobs.has(76))
  assert.ok(!after.jobs.has(89))
  assert.equal(before.batch?.outcome, undefined)
  assert.ok(!before.accepted.has(76) && !before.rejected.has(77))
  assert.equal(before.stats.accepted, 7)
  assert.equal(before.stats.requests_offered, 40)
  assert.equal(after.stats.accepted, 18)
  assert.ok(after.rejected.has(77))
  assert.ok(!at(435).completed.has(77))
  assert.equal(after.batch?.outcome?.latency, 1.664666)
  assert.deepEqual(after.batch?.outcome?.changed, [0, 1, 4, 5])
  assert.equal(place(before.batch!.previous, 40)?.truck, 0)
  assert.equal(place(after.batch!.outcome!.plan, 40)?.truck, 4)
  assert.ok(before.trucks.every((t) => !t.changed))
  assert.deepEqual(
    comparison.trucks.map((t) => ({ ...t, changed: false })),
    before.trucks,
  )
  assert.deepEqual(comparison.stats, after.stats)
  assert.ok(before.feed.every((e) => e.time <= 105))
  assert.ok(!before.trucks.some((t) => t.remaining.some((n) => n >= 76)))
  assert.deepEqual(before.trucks[0].remaining, [9, 37, 40])
  assert.deepEqual(after.trucks[0].remaining, [83, 9, 37])
})

test('every recorded frame preserves truck IDs, physical position and lock before either suffix', () => {
  for (const f of day.frames) {
    const pre = at(f.time, 'pending'),
      post = at(f.time),
      left = at(f.time - 1e-5),
      right = at(f.time + 1e-5)
    for (const [i, t] of f.trucks.entries()) {
      const a = pre.trucks[i],
        b = post.trucks[i]
      assert.equal(a.id, t.id)
      assert.deepEqual(a.xy, t.xy)
      assert.deepEqual(b.xy, t.xy)
      assert.deepEqual(a.remaining, f.previous[i].flat())
      assert.deepEqual(b.remaining, f.plan[i].flat())
      assert.deepEqual(a.onboard, t.onboard)
      assert.deepEqual(a.lock, t.lock)
      if (t.lock) {
        assert.deepEqual(b.lock, t.lock)
        assert.ok([...a.queued, ...b.queued].every((s) => s.start >= t.lock!.end - 1e-7))
      }
      assert.ok(length(left.trucks[i].xy, t.xy) < 0.00002)
      assert.ok(length(right.trucks[i].xy, t.xy) < 0.00002)
    }
    assert.deepEqual(
      [...pre.completed.keys()].sort((a, b) => a - b),
      f.completed,
    )
  }
  assert.notDeepEqual(at(105).trucks[0].xy, [0, 0])
  assert.equal(at(105).trucks[0].queued[0].kind, 'reload')
  assert.equal(at(105).trucks[0].queued[1].start, day.frames[3].trucks[0].available)
})

test('shared times: load once on reveal, handoff at service start, completion only at finish, reload at depot', () => {
  const first = at(18, 'pending'),
    after = at(18)
  assert.deepEqual(first.trucks[5].onboard, [])
  assert.equal(first.trucks[5].lock, null)
  assert.deepEqual(after.trucks[5].onboard, [53, 59, 51, 50, 49])
  assert.equal(after.trucks[5].lock?.kind, 'travel')
  assert.equal(after.feed.filter((e) => e.truck === 5 && e.time === 18).length, 1)
  const e = day.executed[5].find((a) => a.kind === 'service')!
  assert.ok(at(e.start - 1e-6).trucks[5].onboard.includes(e.id))
  assert.ok(!at(e.start).trucks[5].onboard.includes(e.id))
  assert.ok(!at(e.end - 1e-6).completed.has(e.id))
  assert.ok(at(e.end).completed.has(e.id))
  assert.equal(at(e.end).feed.filter((a) => a.order === e.id).length, 1)
  assert.equal(at(131).trucks[0].load, 0)
  assert.equal(at(131).trucks[0].queued[0].kind, 'reload')
  const waiting = at(170).trucks[1]
  assert.equal(waiting.lock, null)
  assert.equal(waiting.executed.at(-1)?.kind, 'wait')
  assert.deepEqual(waiting.xy, at(180).trucks[1].xy)
})

test('requests are not cancellations, effective initial cancellation stays distinct from dynamic totals', () => {
  assert.deepEqual(at(75).batch?.requested, [45])
  assert.equal(at(75).canceled.size, 0)
  assert.deepEqual([...at(105, 'pending').canceled], [10])
  assert.equal(at(105).stats.initial_canceled, 1)
  assert.ok(!at(165).canceled.has(72))
  assert.ok(at(165).rejected.has(72))
  assert.equal(at(221).stats.canceled_after_accept, 0)
  // A canceled package has no service handoff. Only the depot unload removes it.
  const variant = structuredClone(day)
  variant.frames[1].canceled = [49]
  variant.executed[5] = [
    { kind: 'load', start: 18, end: 18, manifest: [49] },
    { kind: 'unload', start: 51, end: 51 },
  ]
  const during = replay(variant, { time: 45, view: 'revised' })
  assert.equal(during.stats.canceled_after_accept, 1)
  assert.deepEqual(during.trucks[5].onboard, [49])
  assert.equal(during.trucks[5].load, 2)
  assert.equal(replay(variant, { time: 51, view: 'revised' }).trucks[5].load, 0)
})

test('seeking backwards and deep links reconstruct identical snapshots without mutation', () => {
  const snapshots = [
    opening,
    { time: 105, view: 'previous' },
    { time: 180.125, view: 'revised' },
    { time: 0, view: 'revised' },
  ] as Cursor[]
  const first = snapshots.map((c) => replay(day, c))
  at(435)
  for (const [i, c] of snapshots.entries())
    assert.deepEqual(replay(day, readCursor(day, dispatchHash(c))), first[i])
  for (const hash of [
    '#dispatch.dev-04.105.pending',
    '#dispatch.dev-03.106.pending',
    '#dispatch.dev-03.436.revised',
    '#dispatch.dev-03.NaN.pending',
  ])
    assert.throws(() => readCursor(day, hash))
})

test('boundary rejects wrong versions, malformed jobs, invalid time, broken links and manifests', () => {
  for (const change of [
    (d: Recording) => (d.version = 'tourmill.dispatch.v2'),
    (d: Recording) => (d.initial.requests[1].xy[0] = Infinity),
    (d: Recording) => (d.frames[1].time = d.frames[0].time),
    (d: Recording) => d.frames[2].previous[0][0].push(2000),
    (d: Recording) => (d.frames[0].trucks[0].id = 9),
    (d: Recording) => (d.frames[0].trucks[0].xy = [0, 0]),
    (d: Recording) => (d.frames[1].latency_ms = -1),
    (d: Recording) => (d.frames[0].arrivals[0].id = 1),
    (d: Recording) => (d.executed[0][1].end = 11),
    (d: Recording) => d.frames[1].trucks[0].onboard.pop(),
    (d: Recording) => d.frames[0].schedule.pop(),
    (d: Recording) => d.completed_ids.pop(),
  ]) {
    const copy = structuredClone(day)
    change(copy)
    assert.throws(() => readRecording(copy), /dispatch recording/)
  }
})
