import source from '../report/wave6b/example.json' with { type: 'json' }
import roads from '../bench/road/data/dc.json' with { type: 'json' }
import type { Action, Job, Plan } from './recording.ts'
import { defaults, fixture, times, type Inputs, type Rates } from './econ-settings.ts'

export type Quote = { fee: number; valid_until: number; pickup: number; start: number; capacity: number }
export type Order = Job & {
  vertex: number
  margin: number
  mandatory?: boolean
  penalty?: number
  eligible?: boolean
  quote?: Quote | null
}
export type Batch = { time: number; arrivals: Order[]; cancel: number[]; slots: number }
type Episode = {
  initial: {
    spec: { fleet: number; capacity: number; reload: number; close: number; depot: number }
    requests: Order[]
    plan: Plan
  }
  events: Batch[]
  rates: Rates & { cutoff: number; sunk_until: number }
}
export type Decision = {
  ms: number
  plan: Plan
  internal: number[]
  external: number[]
  declined: number[]
  changed: number[]
}
type Choice = 'internal' | 'external' | 'decline' | 'initial'
export type Entry = {
  id: number
  action: Choice
  driver: number | null
  cancel: number | null
  done: boolean
  pickup: number | null
  start: number | null
  end: number | null
  earned: number
  fee: number
  penalty: number
  changes: number
  disruption: number
  net: number
}
type Truck = {
  driver: number
  mm: number
  last_return_ms: number
  paid_ms: number
  vehicle: number
  labor: number
}
type Run = {
  decisions: Decision[]
  executed: Action[][]
  ledger: { jobs: Entry[]; trucks: Truck[]; totals: Record<string, number> }
}
export type Day = ReturnType<typeof verify>
export type Totals = ReturnType<typeof bill>
export const dollars = (cents: number) =>
  (cents / 100).toLocaleString('en-US', { style: 'currency', currency: 'USD' })
export const signed = (cents: number) => (cents > 0 ? '+' : '') + dollars(cents)
function check(ok: unknown, what: string): asserts ok {
  if (!ok) throw Error(`Invalid economics data: ${what}.`)
}
const uint = (n: unknown, max = 1e9) => Number.isSafeInteger(n) && Number(n) >= 0 && Number(n) <= max
const near = (a: number, b: number) => Math.abs(a - b) < 1e-8
export function rounded(n: number, denominator: number) {
  check(
    Number.isSafeInteger(n) && n >= 0 && Number.isSafeInteger(denominator) && denominator > 0,
    'nonnegative integer charge',
  )
  return Math.floor((n + Math.floor(denominator / 2)) / denominator)
}
export function quoted(j: Order, percent: number) {
  const q = j.quote
  if (
    !j.eligible ||
    !q ||
    q.fee <= 0 ||
    j.release > q.valid_until ||
    j.demand > q.capacity ||
    q.pickup < j.release ||
    q.pickup > 228 ||
    q.start > j.due + 1e-9 ||
    q.start + j.service > 300 + 1e-9 ||
    Math.max(j.open, q.pickup + roads.ms[0][j.vertex] / 60000) > q.start + 1e-9
  )
    return null
  return { ...q, fee: rounded(q.fee * percent, 100) }
}
export const invoice = (q: Quote, cancel: number | null) =>
  cancel === null || cancel >= q.pickup ? q.fee : 0
export function truckBill(mm: number, returned: number, rates: Rates, sunk = 165) {
  const paid_ms = Math.max(0, returned - sunk * 60000)
  return {
    paid_ms,
    vehicle: rounded(mm * rates.km, 1000000),
    labor: rounded(paid_ms * rates.hour, 3600000),
  }
}
export function bill(entries: Entry[], trucks: Truck[], orders: Order[], rates: Rates) {
  const bills = trucks.map((t) => truckBill(t.mm, t.last_return_ms, rates))
  const sum = (key: 'changes' | 'earned' | 'penalty' | 'fee') => entries.reduce((n, j) => n + j[key], 0)
  const fleet = (key: 'vehicle' | 'labor' | 'paid_ms') => bills.reduce((n, t) => n + t[key], 0)
  const earned = sum('earned'),
    fee = sum('fee'),
    penalty = sum('penalty'),
    changes = sum('changes'),
    disruption = changes * rates.churn,
    vehicle = fleet('vehicle'),
    labor = fleet('labor')
  const offers = entries.filter((e) => e.action !== 'initial'),
    low = offers.filter((e) => orders[e.id].margin <= 1250)
  return {
    earned,
    fee,
    penalty,
    changes,
    disruption,
    vehicle,
    labor,
    net: earned - fee - penalty - disruption - vehicle - labor,
    mm: trucks.reduce((n, t) => n + t.mm, 0),
    paid_ms: fleet('paid_ms'),
    initial: entries.length - offers.length,
    offered: offers.length,
    low: low.length,
    low_completed: low.filter((e) => e.done).length,
    low_canceled: low.filter((e) => e.cancel !== null).length,
    mandatory: offers.filter((e) => orders[e.id].mandatory).length,
    internal: offers.filter((e) => e.done && e.action === 'internal').length,
    external: offers.filter((e) => e.done && e.action === 'external').length,
    rejected: offers.filter((e) => e.action === 'decline').length,
    canceled: offers.filter((e) => e.cancel !== null).length,
    completed: offers.filter((e) => e.done).length,
  }
}
function validateEpisode(episode: Episode) {
  const { initial, events, rates } = episode,
    { spec } = initial
  check(
    initial.plan.length === 7 &&
      initial.plan.every((t) => t.length > 0 && t[0].length === 0) &&
      initial.plan
        .flat(2)
        .toSorted((a, b) => a - b)
        .every((id, i) => id === i + 1) &&
      initial.plan.flat(2).length === 56,
    'initial plan',
  )
  check(
    spec.fleet === 7 &&
      spec.capacity === 18 &&
      spec.close === 300 &&
      spec.depot === 0 &&
      spec.reload === 5 &&
      initial.requests.length === 57 &&
      events.length === 9,
    'fixed day',
  )
  check(
    rates.km === defaults.km &&
      rates.hour === defaults.hour &&
      rates.churn === defaults.churn &&
      rates.sunk_until === 165 &&
      rates.cutoff === 228,
    'recorded rates',
  )
  const orders: Order[] = []
  function add(j: Order, time: number) {
    check(
      j.id === orders.length &&
        uint(j.vertex, 191) &&
        j.xy.length === 2 &&
        j.xy.every((n, i) => n === roads.xy[j.vertex][i]) &&
        j.release === time &&
        uint(j.open, 300) &&
        j.open >= time &&
        uint(j.due, 300) &&
        j.open <= j.due &&
        uint(j.demand, 18) &&
        uint(j.service, 90) &&
        uint(j.margin, 100000),
      'order, coordinates or window',
    )
    check(j.id ? j.demand > 0 : j.vertex === 0 && j.demand === 0 && j.service === 0, 'demand or depot')
    if (time) {
      const q = j.quote
      check(
        typeof j.mandatory === 'boolean' &&
          typeof j.eligible === 'boolean' &&
          uint(j.penalty, 100000) &&
          j.eligible === (q !== null),
        'commercial fields',
      )
      if (q)
        check(
          uint(q.fee, 100000) &&
            q.fee > 0 &&
            uint(q.pickup, 300) &&
            uint(q.valid_until, 300) &&
            q.capacity === 5 &&
            Number.isFinite(q.start) &&
            q.start >= q.pickup,
          'quote',
        )
      if (j.mandatory) check(quoted(j, 100), 'mandatory recourse')
    }
    orders.push(j)
  }
  initial.requests.forEach((j) => add(j, 0))
  for (const [i, b] of events.entries()) {
    check(
      times[i + 1] === b.time &&
        uint(b.slots, 4) &&
        b.slots >= 2 &&
        b.arrivals.filter((j) => j.mandatory).length === 1,
      'batch',
    )
    check(
      b.cancel.every((id) => orders[id]?.release > 0),
      'cancellation',
    )
    b.arrivals.forEach((j) => add(j, b.time))
  }
  check(orders.length === 141, 'offer count')
  return orders
}
function compare(record: Record<string, unknown>, expected: Record<string, unknown>, reason: string) {
  for (const [key, v] of Object.entries(expected))
    check(
      (key === 'start' || key === 'end') && typeof v === 'number' && typeof record[key] === 'number'
        ? near(v, record[key] as number)
        : v === record[key],
      `${reason}: ${key}`,
    )
}
function links(plan: Plan, old: Set<number>) {
  const result = new Map<number, string>()
  plan.forEach((trips, i) => {
    const stops = trips.flat().filter((id) => old.has(id))
    stops.forEach((id, k) => result.set(id, `${i}:${stops[k + 1] ?? 0}`))
  })
  return result
}

// Replay from the numeric development table, independently of Python's Account.
// Only today's current manifests are mutated; snapshots remain immutable.
export function verify(episode: Episode, run: Run, settings: Inputs) {
  const orders = validateEpisode(episode),
    { initial, events } = episode
  check(
    run.decisions.length === events.length &&
      run.executed.length === 7 &&
      run.ledger.trucks.length === 7 &&
      run.ledger.jobs.length === orders.length - 1,
    'incomplete day',
  )
  const actions = new Map<number, Choice>(),
    cancels = new Map<number, number>(),
    changes = new Map<number, number>()
  const served = new Map<number, { driver: number; start: number; end: number }>()
  const pending = new Set(initial.requests.slice(1).map((j) => j.id))
  pending.forEach((id) => actions.set(id, 'initial'))
  const vehicles = run.executed.map(() => ({
    node: 0,
    available: 0,
    cargo: new Set<number>(),
    mm: 0,
    returned: 0,
    index: 0,
  }))
  let plan = structuredClone(initial.plan)
  function advance(time: number, releases = false) {
    run.executed.forEach((row, driver) => {
      const van = vehicles[driver],
        trips = plan[driver]
      while (van.index < row.length && row[van.index].start <= time) {
        const a = row[van.index]
        // Already scheduled actions at the boundary (notably service handoff)
        // precede cancellations. A new manifest cannot depart until admission.
        if (releases && a.start === time && a.kind === 'load' && a.manifest.join() !== trips[1]?.join())
          break
        van.index++
        check(a.start >= van.available - 1e-9 && a.end >= a.start && a.end <= 300 + 1e-9, 'action clock')
        if (a.kind === 'load') {
          check(
            a.start === a.end &&
              !van.node &&
              !van.cargo.size &&
              trips[0].length === 0 &&
              a.manifest.every((id) => Number.isInteger(id) && orders[id]?.release <= time) &&
              a.manifest.reduce((sum, id) => sum + orders[id].demand, 0) <= 18 &&
              a.manifest.join() === trips[1]?.join(),
            'depot load',
          )
          trips.shift()
          van.cargo = new Set(a.manifest)
        } else if (a.kind === 'travel') {
          check(
            Number.isInteger(a.origin) &&
              Number.isInteger(a.dest) &&
              a.origin !== a.dest &&
              a.origin === van.node &&
              a.dest === (trips[0][0] ?? 0),
            'route order',
          )
          const u = orders[a.origin].vertex,
            v = orders[a.dest].vertex
          check(
            near(a.end - a.start, roads.ms[u][v] / 60000) && near(a.distance, roads.mm[u][v] / 1000),
            'road arc',
          )
          van.node = a.dest
          van.mm += roads.mm[u][v]
        } else if (a.kind === 'service') {
          const j = orders[a.id]
          check(
            a.id === van.node &&
              trips[0].shift() === a.id &&
              van.cargo.delete(a.id) &&
              pending.delete(a.id) &&
              a.start >= j.open &&
              a.start <= j.due + 1e-9 &&
              near(a.end - a.start, j.service),
            'service handoff',
          )
          served.set(a.id, { driver, start: a.start, end: a.end })
        } else {
          check(
            a.kind === 'unload' &&
              !van.node &&
              a.start === a.end &&
              [...van.cargo].every((id) => cancels.has(id)),
            'depot unload',
          )
          van.cargo.clear()
          van.returned = Math.round(a.end * 60000)
        }
        van.available = a.end + (a.kind === 'unload' ? 5 : 0)
      }
    })
  }
  const before: Plan[] = []
  events.forEach((b, i) => {
    // Departures generated by this very decision at t are not part of its input.
    advance(b.time, true)
    for (const id of b.cancel) {
      if (
        pending.delete(id) ||
        (actions.get(id) === 'external' && b.time < orders[id].quote!.start && !cancels.has(id))
      )
        cancels.set(id, b.time)
    }
    plan = plan.map((trips) =>
      trips.map((ids) => ids.filter((id) => !cancels.has(id))).filter((ids, k) => !k || ids.length),
    )
    before.push(structuredClone(plan))
    const d = run.decisions[i]
    check(
      d.ms > 0 &&
        d.ms < 100 &&
        Number.isFinite(d.ms) &&
        d.external.length <= b.slots &&
        d.plan.length === 7,
      'batch timing or slots',
    )
    const all = [...d.internal, ...d.external, ...d.declined]
    check(
      all.length === b.arrivals.length && b.arrivals.every((j) => all.includes(j.id)),
      'action partition',
    )
    const old = links(plan, pending),
      next = links(d.plan, pending)
    const disrupted = [...pending].filter((id) => old.get(id) !== next.get(id)).sort((a, b) => a - b)
    check(disrupted.join() === d.changed.join(), 'disruption count')
    disrupted.forEach((id) => changes.set(id, (changes.get(id) ?? 0) + 1))
    for (const j of b.arrivals) {
      const action = d.internal.includes(j.id)
        ? 'internal'
        : d.external.includes(j.id)
          ? 'external'
          : 'decline'
      check(action !== 'decline' || !j.mandatory, 'mandatory decline')
      check(action !== 'external' || quoted(j, settings.percent), 'unavailable courier')
      actions.set(j.id, action)
      if (action === 'internal') pending.add(j.id)
    }
    const ids = d.plan.flat(2)
    check(
      ids.length === pending.size &&
        new Set(ids).size === pending.size &&
        ids.every((id) => pending.has(id)),
      'internal coverage',
    )
    d.plan.forEach((trips, driver) => {
      const live = [...vehicles[driver].cargo].filter((id) => !cancels.has(id))
      check(
        trips.length && trips[0].length === live.length && live.every((id) => trips[0].includes(id)),
        'onboard commitments',
      )
      for (const trip of trips)
        check(trip.reduce((sum, id) => sum + orders[id].demand, 0) <= 18, 'truck capacity')
    })
    plan = structuredClone(d.plan)
  })
  advance(300)
  check(!pending.size, 'undelivered freight')
  const trucks = vehicles.map((v, driver) => {
    check(!v.node && !v.cargo.size && v.index === run.executed[driver].length, 'unfinished truck')
    const t = { driver, mm: v.mm, last_return_ms: v.returned, ...truckBill(v.mm, v.returned, settings) }
    compare(run.ledger.trucks[driver], t, 'truck ledger')
    return t
  })
  const entries = orders.slice(1).map((j) => {
    const id = j.id,
      action = actions.get(id)!,
      cancel = cancels.get(id) ?? null,
      delivery = served.get(id)
    const q = action === 'external' ? quoted(j, settings.percent) : null
    const done = action !== 'decline' && cancel === null
    if (!q) check(done === !!delivery, 'completion')
    const fee = q ? invoice(q, cancel) : 0,
      penalty = action === 'decline' ? j.penalty! : 0,
      earned = done ? j.margin : 0
    const count = changes.get(id) ?? 0,
      disruption = count * settings.churn
    const entry = {
      id,
      action,
      cancel,
      driver: delivery?.driver ?? null,
      pickup: fee ? q!.pickup : null,
      start: delivery?.start ?? (done && q ? q.start : null),
      end: delivery?.end ?? (done && q ? q.start + j.service : null),
      done,
      fee,
      earned,
      penalty,
      changes: count,
      disruption,
      net: earned - fee - penalty - disruption,
    }
    compare(run.ledger.jobs[id - 1], entry, 'order ledger')
    return entry
  })
  const totals = bill(entries, trucks, orders, settings)
  compare(run.ledger.totals, totals, 'day ledger')
  return {
    entries,
    trucks,
    orders,
    totals,
    settings,
    before,
    events,
    decisions: run.decisions,
    executed: run.executed,
    initial: initial.plan,
  }
}
export function readExample(value: unknown) {
  const d = value as Run & { day: string; profile: string; seed: number; episode: Episode }
  check(d?.day === fixture && d.profile === 'dense' && d.seed === 10831, 'fixture identity')
  const result = verify(d.episode, d, defaults)
  check(result.totals.net === 103190, 'recorded contribution')
  return result
}
export const recorded = readExample(source)
export function readRuns(value: unknown, s: Inputs) {
  const policies = s.against === 'recorded' ? [s.policy] : [s.against, s.policy]
  check(Array.isArray(value) && value.length === policies.length, 'native run count')
  const days = policies.map((policy, i) => {
    check(value[i].policy === policy, 'policy mismatch')
    return verify(source.episode as unknown as Episode, value[i], { ...s, policy })
  })
  return { base: days.length === 2 ? days[0] : recorded, day: days.at(-1)! }
}
