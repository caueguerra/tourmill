import { test } from 'node:test'
import assert from 'node:assert/strict'
import { generate, validate, encode, decode, presets, type Scenario } from '../scenario.ts'
import { checkPlan, latest, parse, saving } from '../solver.ts'
import { snapshot } from '../vehicles.ts'

const tiny: Scenario = {
  ...generate(),
  capacity: 5,
  points: [
    { x: 0, y: 0, demand: 0 },
    { x: 1, y: 1, demand: 2 },
    { x: 2, y: 2, demand: 3 },
  ],
}
const output = 'READY\n9000000 111 1000 2000 5\n0 1 2 0\nINITIAL\n0 1 0\n0 2 0\nEND\n'

test('presets are deterministic, bounded, and preserve prefixes', () => {
  for (const i of presets.keys()) {
    const s = generate(i, 368, 400)
    assert.deepEqual(s, generate(i, 368, 400))
    assert.deepEqual(s.points.slice(0, 21), generate(i, 368, 20).points)
    assert.notDeepEqual(s.points, generate(i, 367, 400).points)
    assert.ok(s.points.slice(1).every((p) => Number.isInteger(p.demand) && p.demand > 0))
    assert.deepEqual(validate(s), s)
  }
})

test('share format preserves exact edits, negative coordinates, custom settings and 400 stops', () => {
  const s = generate(3, 999999999, 400, 1000, 999)
  s.points[0].x = -10000
  s.points[40] = { x: 10000, y: -150, demand: 999 }
  assert.deepEqual(decode(encode(s)), s)
  for (const hash of [
    '#junk',
    encode(s).slice(0, -1),
    encode(s).replace('.999.', '.1.'),
    encode(s).replace('v1', 'v2'),
    '#' + 'a'.repeat(4000),
  ])
    assert.throws(() => decode(hash))
})

test('request bounds reject hostile and infeasible input', () => {
  const s = generate()
  for (const bad of [
    null,
    {},
    tiny,
    { ...s, capacity: 2 },
    { ...s, seed: '1 --ms 100' },
    { ...s, budget: 25 },
    { ...s, points: Array(402).fill(s.points[0]) },
  ])
    assert.throws(() => validate(bad))
  for (const patch of [
    { x: Infinity },
    { y: 0.5 },
    { x: 10001 },
    { demand: -1 },
    { demand: 1.5 },
    { demand: 0 },
  ]) {
    const bad = structuredClone(s)
    Object.assign(bad.points[1], patch)
    assert.throws(() => validate(bad))
  }
})

test('per-edge integer rounding, both depot legs, load, and timing units', () => {
  const r = parse(tiny, output)
  assert.deepEqual(r.after, { cost: 5, routes: [{ stops: [1, 2], load: 5, distance: 5 }] })
  assert.equal(r.before.cost, 8)
  assert.equal(r.elapsed, 9)
  assert.equal(r.best, 0.002)
  assert.equal(r.moves, 111)
})

test('reject incomplete, duplicate, overloaded, unknown or malformed routes and inconsistent reports', () => {
  for (const paths of [
    [[0, 1, 0]],
    [[0, 1, 1, 2, 0]],
    [[0, 1, 0, 2, 0]],
    [[1, 2, 0]],
    [[0, 3, 2, 0]],
    [
      [0, 0],
      [0, 1, 2, 0],
    ],
  ])
    assert.throws(() => checkPlan(tiny, paths))
  assert.throws(() => checkPlan({ ...tiny, capacity: 4 }, [[0, 1, 2, 0]]), /capacity/)
  for (const text of [
    '',
    output.replace('END', ''),
    output.replace('READY', 'NOT READY'),
    output.replace('111', 'NaN'),
    output.replace('INITIAL', ''),
    output.replace('2000 5', '2000 6'),
    output.replace('0 2 0', '0 1 0'),
  ])
    assert.throws(() => parse(tiny, text))
})

test('ties, regressions and zero baselines never fabricate savings', () => {
  assert.equal(saving(0, 0), 'No change')
  assert.equal(saving(0, 5), '5 units longer')
  assert.equal(saving(10, 12), '20.0% longer')
})

test('only newest response is accepted, even if abort is ignored; stale errors suppressed', async () => {
  const job = latest(),
    results: string[] = []
  const accept = (s: string) => results.push(s),
    fail = (e: Error) => results.push(e.message)
  const a = Promise.withResolvers<string>(),
    b = Promise.withResolvers<string>()
  const first = job.run(() => a.promise, accept, fail),
    second = job.run(() => b.promise, accept, fail)
  await job.run(async () => 'latest', accept, fail)
  a.resolve('stale')
  b.reject(Error('stale error'))
  await Promise.all([first, second])
  const pending = job.run(async () => 'cancelled', accept, fail)
  job.cancel()
  await pending
  await job.run(
    async () => {
      throw Error('current error')
    },
    accept,
    fail,
  )
  assert.deepEqual(results, ['latest', 'current error'])
})

test('route IDs follow customers rather than solver output order', () => {
  const r = parse(tiny, output)
  r.after = r.before
  const original = snapshot(tiny, r)
  const reordered = snapshot(
    tiny,
    { ...r, after: { ...r.after, routes: r.after.routes.toReversed() } },
    original,
  )
  assert.deepEqual(reordered.after, original.after)
  const merged = snapshot(tiny, parse(tiny, output), original)
  assert.deepEqual(
    merged.after.map((v) => v.id),
    [0],
  )
})
