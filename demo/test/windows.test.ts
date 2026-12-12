import { test } from 'node:test'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { playground } from '../server.ts'
import { parseTimed, position, verifySchedule, accepted, step, type History } from '../schedule.ts'
import {
  editWindow,
  readTimed,
  timedHash,
  rounds,
  validateTimed,
  timedPresets,
  type TimedInput,
} from '../windows.ts'
import { generate, decode, encode } from '../scenario.ts'
import { latest } from '../solver.ts'

const sample: TimedInput = {
  preset: 0,
  seed: 23,
  fleet: 2,
  capacity: 4,
  points: [
    { x: 0, y: 0, demand: 0, ready: 2, due: 18, service: 0 },
    { x: 3, y: 4, demand: 2, ready: 8, due: 8, service: 4 },
    { x: 3, y: 4, demand: 2, ready: 2, due: 12, service: 1 },
  ],
}
const path = [[0, 1, 2, 0]]
const stdout = 'READY\n970000000 2000 19 -1\n0 1 2 0\nEND\n'

test('time windows: wait, exact deadlines, service after due, depot closing and interpolation', () => {
  const s = parseTimed(sample, stdout),
    r = s.routes[0]
  assert.equal(s.elapsed, 970)
  assert.equal(s.first, 0.002)
  assert.equal(s.moves, 19)
  assert.equal(s.distance, 10)
  assert.equal(s.service, 5)
  assert.equal(s.waiting, 1)
  assert.equal(s.returned, 18)
  assert.deepEqual(r.visits[0], {
    from: 0,
    stop: 1,
    leave: 2,
    travel: 5,
    arrival: 7,
    wait: 1,
    start: 8,
    depart: 12,
    slack: 0,
  })
  assert.deepEqual(position(sample, r, 4.5), { x: 1.5, y: 2 })
  for (const t of [7.3, 8, 11.9, 12]) assert.deepEqual(position(sample, r, t), { x: 3, y: 4 })
  assert.deepEqual(position(sample, r, 15.5), { x: 1.5, y: 2 })
  assert.equal(position(sample, r, 18).x, 0)
  assert.throws(() => verifySchedule(editWindow(sample, 0, { ready: 2, due: 17 }), path), /depot/)
  assert.throws(() => verifySchedule(editWindow(sample, 2, { ready: 2, due: 11 }), path), /Late/)
  const fractional = { ...sample, points: [sample.points[0], { ...sample.points[1], x: 1, y: 1 }] }
  assert.equal(verifySchedule(fractional, [[0, 1, 0]]).distance, 2 * Math.SQRT2)
})
test('VRPTW requires exact protocol, valid fleet, depot, capacity and full coverage', () => {
  for (const text of [
    '',
    stdout.replace('-1', '5'),
    stdout.replace('19', '19 0'),
    stdout.replace('2000', '999999999'),
    stdout.replace('END', 'INITIAL\nEND'),
    stdout + 'junk',
    stdout.replace('READY', ''),
    stdout.replace('1 2', '1 0 2'),
  ])
    assert.throws(() => parseTimed(sample, text))
  for (const routes of [
    [],
    [[0, 1, 0]],
    [[1, 2, 0]],
    [[0, 1, 2]],
    [[0, 1, 1, 0]],
    [[0, 3, 0]],
    [[0, -1, 0]],
    [[0, 1.2, 0]],
    [[0, 0]],
    [[0, 1, 0, 2, 0]],
  ])
    assert.throws(() => verifySchedule(sample, routes))
  assert.throws(() => verifySchedule({ ...sample, capacity: 3 }, path), /capacity/)
  assert.throws(
    () =>
      verifySchedule({ ...sample, fleet: 1 }, [
        [0, 1, 0],
        [0, 2, 0],
      ]),
    /fleet/,
  )
})
test('synthetic presets have feasible seed routes, deterministic windows and versioned links', () => {
  for (const i of timedPresets.keys()) {
    const s = rounds(i)
    assert.deepEqual(s, rounds(i))
    assert.deepEqual(readTimed(timedHash(s)), s)
    const paths = Array.from({ length: (s.points.length - 1) / 6 }, (_, r) => [
      0,
      ...Array.from({ length: 6 }, (_, j) => 6 * r + j + 1),
      0,
    ])
    assert.ok(verifySchedule(s, paths).returned <= s.points[0].due)
  }
  const legacy = encode(generate())
  assert.ok(legacy.startsWith('#v1.'))
  assert.deepEqual(decode(legacy), generate())
  assert.throws(() => readTimed(legacy))
  const changed = editWindow(rounds(), 2, { ready: 230, due: 268 })
  assert.deepEqual(readTimed(timedHash(changed)), changed)
  for (const hash of [
    '#tw2.0.1.2.3.1,2,3',
    timedHash(sample) + 'x',
    timedHash(sample).replace('tw2', 'tw3'),
  ])
    assert.throws(() => readTimed(hash))
})
test('typed bounds reject invalid depot, ordering, demand, fleet, total payload and oversized inputs', () => {
  for (const patch of [
    { x: -1 },
    { x: 1.1 },
    { y: 201 },
    { service: 91 },
    { demand: 0 },
    { demand: 5 },
    { ready: 9 },
    { due: 19 },
  ])
    assert.throws(() =>
      validateTimed({ ...sample, points: [sample.points[0], { ...sample.points[1], ...patch }] }),
    )
  for (const patch of [{ demand: 1 }, { service: 1 }, { due: 2 }, { ready: -1 }])
    assert.throws(() =>
      validateTimed({ ...sample, points: [{ ...sample.points[0], ...patch }, sample.points[1]] }),
    )
  for (const patch of [
    { seed: 'probe' },
    { fleet: 26 },
    { capacity: 251 },
    { fleet: 1, capacity: 2 },
    { points: Array(102).fill(sample.points[1]) },
  ])
    assert.throws(() => validateTimed({ ...sample, ...patch }))
})
test('undo/redo restores exact schedules, branching drops redo, cancelled responses cannot enter history', async () => {
  const a = parseTimed(sample, stdout),
    b = parseTimed(sample, stdout.replace('19', '20'))
  let history: History = { past: [], future: [] }
  history = accepted(accepted(history, a), b)
  assert.equal(step(history, true).current, a)
  assert.equal(step(step(history, true), false).current, b)
  assert.equal(accepted(step(history, true), a).future.length, 0)
  const job = latest(),
    delayed = Promise.withResolvers<typeof a>()
  const old = job.run(
    () => delayed.promise,
    (v) => {
      history = accepted(history, v)
    },
    assert.fail,
  )
  job.cancel()
  delayed.resolve(a)
  await old
  assert.equal(history.current, b)
})
test('native VRPTW endpoint: real edit, no incumbent, bad input, origin and cancellation', async (t) => {
  const server = playground().listen(0, '127.0.0.1')
  t.after(() => server.close())
  await once(server, 'listening')
  const address = server.address()
  assert.ok(address && typeof address !== 'string')
  const origin = `http://127.0.0.1:${address.port}`
  const post = (s: unknown, signal?: AbortSignal, from = origin) =>
    fetch(origin + '/solve/windows', {
      method: 'POST',
      headers: { Origin: from, 'Content-Type': 'application/json' },
      body: JSON.stringify(s),
      signal,
    })
  const s = rounds(),
    edited = editWindow(s, 2, { ready: 230, due: 268 })
  assert.equal((await post(s, undefined, 'https://other.example')).status, 403)
  assert.equal((await post({ ...s, seed: 'probe' })).status, 400)
  assert.equal((await post('x'.repeat(25000))).status, 413)
  const abort = new AbortController(),
    pending = post(s, abort.signal)
  setTimeout(() => abort.abort(), 50)
  await assert.rejects(pending, { name: 'AbortError' })
  const baseline = parseTimed(s, await (await post(s)).text())
  const updated = parseTimed(edited, await (await post(edited)).text(), baseline)
  const visit = updated.routes.flatMap((r) => r.visits).find((v) => v.stop === 2)!
  assert.ok(visit.start >= 230 && visit.start <= 268)
  assert.ok(baseline.elapsed > 0 && updated.elapsed > 0)
  assert.notDeepEqual(
    baseline.routes.map((r) => r.stops),
    updated.routes.map((r) => r.stops),
  )
  const none = await post(editWindow(s, 2, { ready: 0, due: 1 }))
  assert.equal(none.status, 204)
  assert.equal(await none.text(), '')
})
