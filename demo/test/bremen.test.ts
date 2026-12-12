import { test } from 'node:test'
import assert from 'node:assert/strict'
import data from '../../report/wave6/development-replay.json' with { type: 'json' }
import legacy from '../../replay/dispatch-v1.json' with { type: 'json' }
import { readBremen } from '../bremen.ts'
import { indexPath, locate, projectBremen, progress } from '../roads.ts'
import { readRecording, length, type Travel } from '../recording.ts'
import {
  bremenOpening,
  readCursor,
  dispatchHash,
  replay,
  reconcile,
  place,
  type Cursor,
} from '../replay.ts'

const day = readBremen(data)
const roads = day.roads!
const at = (time: number, view: Cursor['view'] = 'revised') => replay(day, { time, view })

test('directed edges use time, not chord or length; boundaries skip zero-time edges', () => {
  const path = indexPath({
    coordinates: [
      [8.8, 53],
      [8.81, 53],
      [8.81, 53.01],
      [8.81, 53.01],
      [8.82, 53.01],
    ],
    edge_ms: [100, 900, 0, 100],
  })
  assert.deepEqual(locate(path, 0).xy, [8.8, 53])
  assert.deepEqual(locate(path, 100).xy, [8.81, 53])
  assert.equal(locate(path, 1000).edge, 3)
  assert.deepEqual(locate(path, 1100).xy, [8.82, 53.01])
  const middle = locate(path, 550)
  assert.ok(length(middle.xy, [8.81, 53.005]) < 1e-10)
  assert.ok(Math.abs(middle.meters / path.meters - 0.5) < 0.001)
  assert.ok(locate(path, 100).meters / path.meters > 0.2)
  const outward = roads.paths.get('0:93')!,
    back = roads.paths.get('93:0')!
  assert.notEqual(outward.duration, back.duration)
  assert.notDeepEqual(outward.coordinates, back.coordinates.toReversed())
  assert.ok(projectBremen([8.81, 53.08])[0] > 0 && projectBremen([8.81, 53.08])[1] < 0)
})

test('all recorded locks agree with absolute edge clocks and are invariant across reveal and seek', () => {
  for (const f of day.frames) {
    const a = at(f.time, 'pending'),
      b = at(f.time),
      c = at(f.time, 'previous')
    assert.equal(a.batch?.outcome, undefined)
    assert.deepEqual(
      a.trucks.map((t) => t.remaining),
      f.previous.map((p) => p.flat()),
    )
    assert.deepEqual(
      b.trucks.map((t) => t.remaining),
      f.plan.map((p) => p.flat()),
    )
    for (const truck of f.trucks) {
      const i = truck.id
      for (const s of [a, b, c]) assert.deepEqual(s.trucks[i].xy, truck.xy)
      if (truck.lock?.kind !== 'travel') continue
      assert.equal(a.trucks[i].lockedPoints, b.trucks[i].lockedPoints)
      assert.equal(a.trucks[i].lockedPoints, c.trucks[i].lockedPoints)
      assert.ok(length(progress(roads, truck.lock, f.time).xy, truck.xy) < 1e-10)
      assert.ok(length(at(f.time - 1e-6).trucks[i].xy, at(f.time + 1e-6).trucks[i].xy) < 1e-6)
    }
  }
  const s = at(119, 'pending'),
    r = at(119)
  assert.equal(s.trucks[2].lock?.kind, 'travel')
  assert.notDeepEqual(s.trucks[2].xy, s.jobs.get(0)!.xy)
  assert.equal(place(s.batch!.previous, 93)?.truck, 1)
  assert.equal(place(r.batch!.outcome!.plan, 93)?.truck, 2)
  assert.deepEqual(r.trucks[2].manifests, [[93, 102, 111]])
  const end = r.trucks[2].lock!.end
  assert.equal(at(end).trucks[2].load, 0)
  assert.equal(at(end).trucks[2].queued[0].kind, 'reload')
  assert.ok(at(end + 5).trucks[2].onboard.includes(93))
  assert.deepEqual(at(119, 'pending'), s)
})

test('no future order, verdict, geometry or invented travel leaks into earlier plans', () => {
  const start = at(0),
    first = at(12, 'pending'),
    cancel = at(30, 'previous')
  assert.ok(start.trucks.every((t) => !t.queued.some((s) => s.kind === 'travel')))
  assert.equal(start.jobs.size, 49)
  assert.equal(start.stats.distance, 0)
  assert.ok(!first.trucks[5].lock && !first.accepted.size)
  assert.ok(first.trucks.some((t) => t.incomplete))
  assert.ok(!first.trucks.flatMap((t) => t.queued).some((s) => s.points))
  assert.ok(cancel.trucks[0].incomplete)
  assert.deepEqual(cancel.trucks[0].remaining.slice(0, 2), [6, 7])
  assert.ok(!cancel.trucks[0].queued.some((s) => s.id === 6))
  assert.ok(at(30).trucks[0].queued.some((s) => s.id === 6 && s.points))
  assert.ok(!at(118.9).jobs.has(102))
  assert.ok(at(119, 'pending').jobs.has(102))
  assert.ok(!at(119, 'pending').accepted.has(102))
  assert.ok(at(119).accepted.has(102))
  assert.ok(at(119).rejected.has(105))
  assert.ok(!at(119).jobs.has(114))
  assert.equal(at(119).batch?.outcome?.latency, 3.669916)
  assert.ok(at(119).stats.distance < data.stats.meters)
  assert.equal(at(119).trucks[4].queued[0].kind, 'wait')
  assert.equal(at(119).trucks[4].queued[0].end, 124)
})

test('cancellation is effective before comparison; canceled freight stays until unload', () => {
  const s = at(12, 'pending')
  assert.deepEqual([...s.canceled], [20, 48])
  assert.equal(s.stats.initial_canceled, 2)
  assert.ok(s.trucks[1].onboard.includes(20))
  assert.ok(!s.trucks[1].remaining.includes(20))
  const unload = day.executed[1].find((a) => a.kind === 'unload')!
  assert.ok(at(unload.start - 1e-6).trucks[1].onboard.includes(20))
  assert.equal(at(unload.start).trucks[1].load, 0)
  assert.deepEqual(at(119).batch!.requested, [8, 39])
  assert.deepEqual(at(119).batch!.canceled, [])
  const service = day.executed[2].find((a) => a.kind === 'service' && a.id === 93)!
  assert.ok(!at(service.start).completed.has(93))
  assert.ok(at(service.end).completed.has(93))
})

test('edge distance changes with speed; totals reconcile to meters, drive and wait seconds', () => {
  const leg = day.executed[0][1] as Travel
  const ms = roads.paths.get('0:1')!.duration / 2
  const part = progress(roads, leg, leg.start + ms / 60000)
  assert.ok(Math.abs(part.meters - leg.distance / 2) > 1)
  const end = at(290)
  const { distance, ...stats } = reconcile(day)
  const { meters, drive_seconds, wait_seconds, ...counts } = data.stats
  assert.deepEqual(stats, counts)
  assert.ok(Math.abs(distance - meters) < 1e-6)
  assert.ok(Math.abs(end.driveSeconds - drive_seconds) < 1e-6)
  assert.ok(Math.abs(end.waitSeconds - wait_seconds) < 1e-6)
  assert.equal(end.stats.completed, 64)
  assert.equal(end.stats.initial_completed, 45)
  assert.ok(end.trucks.every((t) => !t.lock && !t.remaining.length && !t.onboard.length))
})

test('road-v1 links round-trip comparison and fractional times, legacy stays Cartesian', () => {
  const cart = readRecording(legacy)
  assert.deepEqual(readCursor(day, '#dispatch'), bremenOpening)
  for (const cursor of [
    bremenOpening,
    { time: 119, view: 'previous' },
    { time: 119, view: 'revised' },
    { time: 123.75, view: 'revised' },
  ] as Cursor[]) {
    const hash = dispatchHash(cursor, day)
    assert.deepEqual(readCursor(day, hash), cursor)
    assert.throws(() => readCursor(cart, hash))
  }
  assert.deepEqual(readCursor(cart, '#dispatch.dev-03.105.pending'), { time: 105, view: 'pending' })
  for (const hash of [
    '#dispatch.dev-03.105.pending',
    '#dispatch.road-v2.bremen.dev-02.119.pending',
    '#dispatch.road-v1.bremen.dev-02.119.5.previous',
    '#dispatch.road-v1.bremen.dev-02.291.revised',
  ])
    assert.throws(() => readCursor(day, hash))
})

test('road input rejects bad schema, path direction, missing geometry, units and clock drift', () => {
  assert.throws(() => readRecording(data))
  assert.throws(() => readBremen(legacy))
  for (const mutate of [
    (d: typeof data) => (d.version = 'tourmill.road.v2'),
    (d: typeof data) => (d.units.edge_ms = 'minutes'),
    (d: typeof data) => Reflect.deleteProperty(d.geometry, '0:1'),
    (d: typeof data) => d.geometry['0:1'].coordinates.reverse(),
    (d: typeof data) => d.geometry['0:1'].coordinates[3].reverse(),
    (d: typeof data) => d.geometry['0:1'].edge_ms.pop(),
    (d: typeof data) => (d.geometry['0:1'].edge_ms[0] = -1),
    (d: typeof data) => d.geometry['0:1'].edge_ms[0]++,
    (d: typeof data) => (d.frames[0].time = 31),
    (d: typeof data) => (d.frames[2].trucks[1].xy[0] = Infinity),
    (d: typeof data) => (d.frames[1].trucks[0].id = 10),
    (d: typeof data) => (d.initial.requests[1].id = 0),
    (d: typeof data) => (d.executed[0][1].geometry = '1:0'),
  ]) {
    const copy = structuredClone(data)
    mutate(copy)
    assert.throws(() => readBremen(copy))
  }
})
