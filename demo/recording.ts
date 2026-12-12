import { isBremen, keyFor, locate, type Roads } from './roads.ts'
import schema from '../replay/schema.json' with { type: 'json' }

export type XY = [number, number]
export type Job = {
  id: number
  xy: XY
  release: number
  open: number
  due: number
  demand: number
  service: number
}
export type Travel = {
  kind: 'travel'
  geometry?: string
  origin: number
  dest: number
  distance: number
  start: number
  end: number
}
export type Service = { kind: 'service'; id: number; arrival: number; start: number; end: number }
export type Lock = Travel | Service
export type Action =
  | Lock
  | { kind: 'load'; manifest: number[]; start: number; end: number }
  | { kind: 'unload'; start: number; end: number }
export type Truck = {
  id: number
  node: number
  xy: XY
  ready: number
  available: number
  onboard: number[]
  load: number
  lock: Lock | null
}
export type Plan = number[][][]
type Decision = {
  plan: Plan
  accepted: number[]
  rejected: number[]
  disrupted: number[]
  latency_ms: number
}
export type Frame = Decision & {
  time: number
  trucks: Truck[]
  previous: Plan
  arrivals: Job[]
  cancel_requested: number[]
  canceled: number[]
  canceled_to_date: number[]
  completed: number[]
  schedule: Action[][]
}
export type Stats = {
  distance: number
  requests_offered: number
  accepted: number
  rejected: number
  completed: number
  canceled_after_accept: number
  initial_completed: number
  initial_canceled: number
  disrupted_stops: number
  active_vehicles: number
}
export type Recording = {
  version: string
  day: string
  seed: number
  initial: {
    spec: { fleet: number; capacity: number; close: number; reload: number; depot: number }
    requests: Job[]
    plan: Plan
  }
  frames: Frame[]
  decisions: Decision[]
  executed: Action[][]
  completed_ids: number[]
  stats: Stats
  roads?: Roads
}

// Only the vocabulary in the checked-in, local v1 schema. Never resolve URLs
// or evaluate a schema supplied by the data. Extra recording fields are OK.
type Rule = {
  type?: string
  $ref?: string
  oneOf?: Rule[]
  const?: unknown
  required?: string[]
  properties?: Record<string, Rule | undefined>
  items?: Rule
  minItems?: number
  maxItems?: number
}
function shape(value: unknown, rule: Rule): boolean {
  if (rule.$ref)
    return shape(value, (schema.$defs as Record<string, Rule>)[rule.$ref.split('/').at(-1)!])
  if (rule.oneOf) return rule.oneOf.filter((branch) => shape(value, branch)).length === 1
  if ('const' in rule) return value === rule.const
  switch (rule.type) {
    case 'object':
      return (
        !!value &&
        typeof value === 'object' &&
        !Array.isArray(value) &&
        rule.required!.every(
          (k) =>
            Object.hasOwn(value, k) &&
            shape((value as Record<string, unknown>)[k], rule.properties![k]!),
        )
      )
    case 'array':
      return (
        Array.isArray(value) &&
        value.length >= (rule.minItems ?? 0) &&
        value.length <= (rule.maxItems ?? 4096) &&
        value.every((v) => shape(v, rule.items!))
      )
    case 'integer':
      return Number.isSafeInteger(value)
    case 'number':
      return Number.isFinite(value)
    case 'string':
      return typeof value === 'string'
    case 'null':
      return value === null
    default:
      return false
  }
}
function check(valid: unknown, reason: string): asserts valid {
  if (!valid) throw Error(`Invalid dispatch recording: ${reason}.`)
}
const near = (a: number, b: number) => Math.abs(a - b) < 1e-7
const same = (a: number[], b: number[]) =>
  a.length === b.length && new Set(a).size === a.length && a.every((id) => b.includes(id))
const coordinate = (p: XY) => p.every((v) => Math.abs(v) <= 10000)
export function interpolate(a: XY, b: XY, fraction: number): XY {
  return [a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction]
}
export function length(a: XY, b: XY) {
  return Math.hypot(b[0] - a[0], b[1] - a[1])
}

export function readRecording(value: unknown): Recording {
  const d = value as Recording
  if (d?.version !== 'tourmill.dispatch.v1')
    throw Error('Unsupported dispatch recording. Expected tourmill.dispatch.v1.')
  check(shape(value, schema), 'missing fields or incompatible data types')
  check(d.day === 'dev-03' && d.seed === 1009, 'unexpected Cartesian day')
  // Never interpret extension fields on a Cartesian recording as a road index.
  return validateTimeline({ ...d, roads: undefined })
}

// Shared fields have the same event algebra. Road v1 does not include the
// Cartesian envelope, completed_ids or cumulative cancellations.
export function checkTimelineShape(value: unknown): asserts value is Recording {
  const frame = {
    ...schema.$defs.frame,
    required: schema.$defs.frame.required.filter((k) => k !== 'canceled_to_date'),
  }
  const common: Rule = {
    type: 'object',
    required: ['initial', 'frames', 'executed', 'decisions'],
    properties: { ...schema.properties, frames: { ...schema.properties.frames, items: frame } },
  }
  check(shape(value, common), 'invalid timeline fields')
}
export function validateTimeline(d: Recording) {
  const roads = d.roads
  const { fleet, capacity, close, reload } = d.initial.spec
  check(
    fleet > 0 &&
      fleet <= 32 &&
      capacity > 0 &&
      capacity <= 10000 &&
      close > 0 &&
      close <= 1440 &&
      reload >= 0 &&
      reload <= close,
    'day or fleet limits',
  )
  const jobs = new Map<number, Job>()
  function add(j: Job, release: number) {
    check(
      !jobs.has(j.id) &&
        j.id >= 0 &&
        j.id <= 100000 &&
        (roads ? isBremen(j.xy) : coordinate(j.xy)) &&
        j.release === release &&
        j.open >= release &&
        j.open <= j.due &&
        j.due <= close &&
        j.service >= 0 &&
        j.service <= close &&
        j.demand <= capacity &&
        j.demand >= (j.id ? 1 : 0),
      'job ID, demand or window',
    )
    jobs.set(j.id, j)
  }
  d.initial.requests.forEach((j) => add(j, 0))
  check(jobs.get(0)?.demand === 0 && jobs.get(0)?.service === 0, 'depot')
  function ids(list: number[]) {
    check(
      new Set(list).size === list.length && list.every((id) => id > 0 && jobs.has(id)),
      'unknown or repeated stop',
    )
  }
  function load(list: number[]) {
    ids(list)
    return list.reduce((n, id) => n + jobs.get(id)!.demand, 0)
  }
  function plan(plan: Plan) {
    check(plan.length === fleet, 'truck count')
    ids(plan.flat(2))
    for (const trips of plan) for (const trip of trips) check(load(trip) <= capacity, 'overloaded trip')
  }
  function action(e: Action, after: number) {
    check(e.start >= after - 1e-7 && e.end >= e.start && e.end <= close + 1e-7, 'action time')
    if (e.kind === 'travel') {
      const a = jobs.get(e.origin),
        b = jobs.get(e.dest)
      check(a && b && b.release <= e.start, 'travel endpoints')
      if (roads) {
        const key = keyFor(e.origin, e.dest),
          path = roads.paths.get(key)
        check(
          e.geometry === key &&
            path &&
            near(path.duration, (e.end - e.start) * 60000) &&
            Math.abs(path.meters - e.distance) < 0.002,
          'directed geometry, duration or meters',
        )
      } else
        check(near(length(a.xy, b.xy), e.distance) && near(e.end - e.start, e.distance), 'travel leg')
    } else if (e.kind === 'service') {
      const job = jobs.get(e.id)
      check(
        job &&
          e.id > 0 &&
          e.arrival >= after - 1e-7 &&
          e.arrival <= e.start &&
          e.start >= job.open &&
          e.start <= job.due + 1e-7 &&
          near(e.end - e.start, job.service),
        'service time',
      )
    } else {
      check(e.start === e.end, 'depot action duration')
      if (e.kind === 'load')
        check(
          load(e.manifest) <= capacity && e.manifest.every((id) => jobs.get(id)!.release <= e.start),
          'manifest',
        )
    }
  }
  function row(actions: Action[], node: number, from: number) {
    let departure = from
    for (const e of actions) {
      action(e, from)
      if (e.kind === 'unload') departure = e.end + reload
      if (e.kind === 'load') check(e.start >= departure - 1e-7, 'depot turnaround')
      if (e.kind === 'travel') {
        check(e.origin === node, 'disconnected travel')
        node = e.dest
      } else if (e.kind === 'service') check(node === e.id, 'service location')
      else check(node === 0, 'load away from depot')
      from = e.end
    }
    check(node === 0, 'missing depot return')
  }
  plan(d.initial.plan)
  check(
    d.initial.plan.every((trips) => trips[0].length === 0),
    'initial onboard cargo',
  )
  check(same(d.initial.plan.flat(2), [...jobs.keys()].filter(Boolean)), 'initial coverage')
  check(
    d.frames.length === d.decisions.length && d.frames.length <= 512 && d.executed.length === fleet,
    'record counts',
  )
  let last = 0
  const canceled: number[] = [],
    rejected = new Set<number>()
  for (const [i, f] of d.frames.entries()) {
    check(
      f.time > last &&
        f.time <= close &&
        f.latency_ms >= 0 &&
        f.latency_ms < 1e6 &&
        f.trucks.length === fleet &&
        f.schedule.length === fleet,
      'decision clock or fleet',
    )
    last = f.time
    plan(f.previous)
    for (const list of [f.completed, f.cancel_requested, f.canceled, f.disrupted]) ids(list)
    canceled.push(...f.canceled)
    check(
      same(canceled, f.canceled_to_date) &&
        f.canceled.every(
          (id) => f.cancel_requested.includes(id) && !rejected.has(id) && !f.completed.includes(id),
        ) &&
        f.disrupted.every((id) => f.previous.flat(2).includes(id)),
      'cancellations or disruptions',
    )
    f.arrivals.forEach((j) => add(j, f.time))
    check(
      same(
        [...f.accepted, ...f.rejected],
        f.arrivals.map((j) => j.id),
      ),
      'verdict coverage',
    )
    f.rejected.forEach((id) => rejected.add(id))
    plan(f.plan)
    check(
      f.plan.flat(2).every((id) => !rejected.has(id)),
      'rejected job in plan',
    )
    const actual = d.executed.flatMap((row) =>
      row.flatMap((a) => (a.kind === 'service' && a.end <= f.time ? [a.id] : [])),
    )
    check(same(f.completed, actual), 'completion snapshot')
    check(
      same(f.plan.flat(2), [...f.previous.flat(2), ...f.accepted]) &&
        !f.previous.flat(2).some((id) => canceled.includes(id) || f.completed.includes(id)),
      'revised plan coverage',
    )
    const compact = d.decisions[i]
    for (const k of ['plan', 'accepted', 'rejected', 'disrupted', 'latency_ms'] as const)
      check(JSON.stringify(f[k]) === JSON.stringify(compact[k]), 'inconsistent decision')
    f.trucks.forEach((t, index) => {
      check(
        index === t.id &&
          jobs.has(t.node) &&
          coordinate(t.xy) &&
          t.load === load(t.onboard) &&
          t.load <= capacity &&
          t.ready >= 0 &&
          near(
            t.available,
            Math.max(f.time, t.ready + (t.lock?.kind === 'travel' && t.node === 0 ? reload : 0)),
          ) &&
          t.available <= close + reload,
        'truck snapshot',
      )
      const past = d.executed[index].filter((a) => a.start < f.time)
      const current = past.at(-1)
      const committed = current && current.end > f.time ? current : null
      check(
        (!committed && !t.lock) ||
          (committed &&
            t.lock &&
            committed.kind === t.lock.kind &&
            committed.start === t.lock.start &&
            committed.end === t.lock.end &&
            (committed.kind === 'travel'
              ? committed.dest === t.node
              : committed.kind === 'service' && committed.id === t.node)),
        'execution lock mismatch',
      )
      let cargo: number[] = []
      for (const a of past) {
        if (a.kind === 'load') cargo = [...a.manifest]
        if (a.kind === 'service') cargo = cargo.filter((id) => id !== a.id)
        if (a.kind === 'unload') cargo = []
      }
      const deliverable = cargo.filter((id) => !canceled.includes(id))
      check(
        same(t.onboard, cargo) &&
          same(f.previous[index][0], deliverable) &&
          same(f.plan[index][0], deliverable),
        'onboard suffix',
      )
      let xy = jobs.get(t.node)!.xy
      if (t.lock) {
        const e = t.lock
        action(e, 0)
        check(
          (e.kind === 'travel' || e.kind === 'service') &&
            e.start <= f.time &&
            e.end > f.time &&
            e.end === t.ready &&
            (e.kind === 'travel' ? e.dest : e.id) === t.node,
          'locked action',
        )
        if (e.kind === 'travel') {
          xy = roads
            ? locate(roads.paths.get(keyFor(e.origin, e.dest))!, (f.time - e.start) * 60000).xy
            : interpolate(jobs.get(e.origin)!.xy, xy, (f.time - e.start) / (e.end - e.start))
        }
      }
      check(length(t.xy, xy) < 1e-7, 'physical position')
      row(f.schedule[index], t.node, Math.max(f.time, t.ready))
      const loads = f.schedule[index].flatMap((e) => (e.kind === 'load' ? [e.manifest] : []))
      check(JSON.stringify(loads) === JSON.stringify(f.plan[index].slice(1)), 'future manifests')
      const suffix = f.schedule[index].flatMap((e) => (e.kind === 'service' ? [e.id] : []))
      check(suffix.join() === f.plan[index].flat().join(), 'forecast visits')
    })
  }
  const completed: number[] = []
  for (const actions of d.executed) {
    row(actions, 0, 0)
    let available = 0,
      freight = new Set<number>()
    for (const e of actions) {
      if (e.kind === 'load') {
        check(
          e.start >= available - 1e-7 && !freight.size && e.manifest.every((id) => !rejected.has(id)),
          'depot departure',
        )
        freight = new Set(e.manifest)
      } else if (e.kind === 'unload') {
        check(
          [...freight].every((id) => canceled.includes(id)),
          'undelivered cargo',
        )
        freight.clear()
        available = e.end + reload
      } else if (e.kind === 'service') {
        check(freight.delete(e.id) && !canceled.includes(e.id), 'unavailable delivery')
        completed.push(e.id)
      }
    }
  }
  check(same(completed, d.completed_ids), 'completed IDs')
  for (const n of Object.values(d.stats)) check(typeof n !== 'number' || n >= 0, 'negative totals')
  return d
}
