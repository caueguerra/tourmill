import { keyFor, progress, type Roads } from './roads.ts'
import {
  interpolate,
  length,
  type Action,
  type Job,
  type Lock,
  type Plan,
  type Recording,
  type Stats,
  type Truck,
  type XY,
} from './recording.ts'

export type Cursor = { time: number; view: 'pending' | 'previous' | 'revised' }
export const opening: Cursor = { time: 105, view: 'pending' }
export const bremenOpening: Cursor = { time: 119, view: 'pending' }
export function dispatchHash(cursor: Cursor, day?: Recording) {
  const name = day?.roads ? 'road-v1.bremen.dev-02' : 'dev-03'
  return `#dispatch.${name}.${cursor.time}.${cursor.view}`
}
export function readCursor(day: Recording, hash: string): Cursor {
  if (!hash || hash === '#dispatch') return day.roads ? bremenOpening : opening
  const match = (
    day.roads
      ? /^#dispatch\.road-v1\.bremen\.dev-02\.(\d+(?:\.\d+)?)\.(pending|previous|revised)$/
      : /^#dispatch\.dev-03\.(\d+(?:\.\d+)?)\.(pending|previous|revised)$/
  ).exec(hash)
  if (
    !match ||
    +match[1] > day.initial.spec.close ||
    (match[2] !== 'revised' && !day.frames.some((f) => f.time === +match[1]))
  )
    throw Error('Unknown recording, time or decision. Showing the opening event.')
  return { time: +match[1], view: match[2] as Cursor['view'] }
}
export type Segment = {
  kind: 'travel' | 'service' | 'wait' | 'reload'
  start: number
  end: number
  id: number
  origin?: number
  points?: string
}
export type Feed = {
  time: number
  title: string
  detail: string
  truck?: number
  order?: number
  decision?: boolean
}
export function place(plan: Plan, id: number) {
  for (const [truck, trips] of plan.entries()) {
    const all = trips.flat()
    for (const [trip, ids] of trips.entries()) {
      const index = ids.indexOf(id)
      if (index >= 0)
        return { truck, trip, index, next: ids[index + 1] ?? 0, nextJob: all[all.indexOf(id) + 1] ?? 0 }
    }
  }
}

// The initial plan and post-cancellation previous plan have no event arrays.
// Expand only those recorded sequences. No route search or reassignment.
export function project(
  jobs: Map<number, Job>,
  trips: number[][],
  reload: number,
  truck?: Truck,
  roads?: Roads,
  before = 0,
): Action[] {
  const actions: Action[] = []
  let node = truck?.node ?? 0,
    time = truck?.available ?? 0
  function travel(dest: number) {
    if (dest === node) return true
    const key = keyFor(node, dest)
    // No forecast time can be inferred downstream of a missing directed edge.
    if (roads && (roads.firstForecast.get(key) ?? Infinity) >= before) return false
    const path = roads?.paths.get(key)
    const distance = path?.meters ?? length(jobs.get(node)!.xy, jobs.get(dest)!.xy)
    const duration = path ? path.duration / 60000 : distance
    actions.push({ kind: 'travel', origin: node, dest, distance, start: time, end: time + duration })
    time += duration
    node = dest
    return true
  }
  if (truck?.lock?.kind === 'travel' && !truck.node)
    actions.push({ kind: 'unload', start: truck.ready, end: truck.ready })
  for (const [i, trip] of trips.entries()) {
    if (i > 0) actions.push({ kind: 'load', manifest: trip, start: time, end: time })
    for (const id of trip) {
      if (!travel(id)) return actions
      const job = jobs.get(id)!,
        start = Math.max(time, job.open)
      actions.push({ kind: 'service', arrival: time, id, start, end: start + job.service })
      time = start + job.service
    }
    if (node !== 0) {
      if (!travel(0)) return actions
      actions.push({ kind: 'unload', start: time, end: time })
      time += reload
    }
  }
  return actions
}

// Historical gaps at a customer include waits that straddle a replanning
// boundary (the next forecast's arrival may be reset to the decision time).
function segments(actions: Action[], reload: number, roads?: Roads, through = Infinity): Segment[] {
  const result: Segment[] = []
  let last = 0,
    node = 0
  for (const a of actions) {
    if (a.kind === 'travel') {
      const points = roads ? progress(roads, a, through).driven : undefined
      result.push({ kind: 'travel', id: a.dest, origin: a.origin, start: a.start, end: a.end, points })
      node = a.dest
    } else if (a.kind === 'service') {
      const arrival = node === a.id ? last : a.arrival
      if (arrival < a.start) result.push({ kind: 'wait', id: a.id, start: arrival, end: a.start })
      result.push({ kind: 'service', id: a.id, start: a.start, end: a.end })
      node = a.id
    } else if (a.kind === 'unload')
      result.push({ kind: 'reload', id: 0, start: a.start, end: a.start + reload })
    last = a.end
  }
  return result
}
export function replay(day: Recording, cursor: Cursor) {
  const { time, view } = cursor,
    { initial, frames, roads } = day,
    { close, reload } = initial.spec
  const index = frames.findLastIndex((f) => f.time <= time)
  const frame = frames[index],
    exact = frame?.time === time
  const pending = exact && view === 'pending',
    previous = exact && view !== 'revised'
  const jobs = new Map(initial.requests.map((j) => [j.id, j]))
  const accepted = new Set<number>(),
    rejected = new Set<number>(),
    canceled = new Set<number>(),
    completed = new Map<number, number>()
  const feed: Feed[] = []
  let disrupted = 0
  for (let n = 0; n <= index; n++) {
    const f = frames[n],
      hidden = pending && n === index
    f.arrivals.forEach((j) => jobs.set(j.id, j))
    f.canceled.forEach((id) => canceled.add(id))
    for (const id of f.cancel_requested)
      feed.push({
        time: f.time,
        order: id,
        title: 'Cancellation',
        detail: `#${id} · ${f.canceled.includes(id) ? 'canceled' : 'requested, not applied'}`,
      })
    feed.push({
      time: f.time,
      decision: true,
      title: `${f.arrivals.length} arrivals`,
      detail: hidden
        ? 'Awaiting reveal'
        : `${f.accepted.length} accepted · ${f.rejected.length} rejected`,
    })
    if (hidden) continue
    f.accepted.forEach((id) => accepted.add(id))
    f.rejected.forEach((id) => rejected.add(id))
    disrupted += f.disrupted.length
  }
  const plan = frame ? (previous ? frame.previous : frame.plan) : initial.plan
  const changed =
    frame && !pending
      ? plan.flatMap((_, i) =>
          JSON.stringify(frame.previous[i]) !== JSON.stringify(frame.plan[i]) ? [i] : [],
        )
      : []
  const batch = frame && {
    time: frame.time,
    incoming: frame.arrivals.map((j) => j.id),
    requested: frame.cancel_requested,
    canceled: frame.canceled,
    locks: frame.trucks.map((t) => t.lock),
    previous: frame.previous,
    outcome: pending
      ? undefined
      : {
          accepted: frame.accepted,
          rejected: frame.rejected,
          latency: frame.latency_ms,
          disrupted: frame.disrupted,
          plan: frame.plan,
          changed,
        },
  }
  let distance = 0,
    active = 0
  const trucks = day.executed.map((actions, id) => {
    // At a decision, starts exactly on that tick belong to the revised plan.
    // Completion is inclusive. A locked leg is never replaced by a forecast.
    let lockedPoints: string | undefined
    const past = actions.filter((e) => e.start < time || (!previous && e.start === time))
    let xy: XY = jobs.get(0)!.xy,
      lock: Lock | null = null,
      onboard: number[] = [],
      node = 0
    if (past.some((a) => a.kind === 'load')) active++
    for (const e of past) {
      if (e.kind === 'load') {
        onboard = [...e.manifest]
        feed.push({
          time: e.start,
          title: `T${id} · Loaded`,
          truck: id,
          detail: `${onboard.length} orders at depot`,
        })
      } else if (e.kind === 'unload') {
        onboard = []
        feed.push({ time: e.end, title: `T${id} · Returned`, truck: id, detail: 'Unloaded at depot' })
      } else if (e.kind === 'travel') {
        const ratio = e.end <= time ? 1 : (time - e.start) / (e.end - e.start)
        if (roads) {
          const position = progress(roads, e, time)
          xy = position.xy
          distance += position.meters
          if (e.end > time) lockedPoints = position.locked
        } else {
          xy = interpolate(jobs.get(e.origin)!.xy, jobs.get(e.dest)!.xy, ratio)
          distance += e.distance * ratio
        }
        node = e.dest
        if (e.end > time) lock = e
      } else {
        onboard = onboard.filter((n) => n !== e.id)
        if (e.end > time) lock = e
        else {
          completed.set(e.id, id)
          feed.push({
            time: e.end,
            title: `T${id} · Delivered`,
            truck: id,
            order: e.id,
            detail: `#${e.id} · ${jobs.get(e.id)!.release ? 'Dynamic' : 'Initial'} order`,
          })
        }
      }
    }
    const snapshot = exact ? frame.trucks[id] : undefined
    if (snapshot) {
      xy = snapshot.xy
      if (previous) {
        onboard = snapshot.onboard
        lock = snapshot.lock
      }
    }
    const forecast =
      frame && !previous
        ? frame.schedule[id]
        : project(jobs, plan[id], reload, snapshot, roads, frame?.time)
    const history = segments(past, reload, roads, time)
    const last = past.at(-1)
    if (node && last?.kind === 'travel' && last.end < time)
      history.push({ kind: 'wait', id: node, start: last.end, end: time })
    const executed = history
      .filter((s) => s.start < time)
      .map((s) => ({ ...s, end: Math.min(time, s.end) }))
    const queued = segments(forecast, reload, roads)
      .filter((s) => s.end > time && s.start >= (lock?.end ?? 0) - 1e-7)
      .map((s) => ({ ...s, start: Math.max(time, s.start) }))
    const turnaround = history.find((s) => s.kind === 'reload' && s.end > time)
    if (turnaround && !queued.some((s) => s.kind === 'reload' && s.start === time))
      queued.unshift({ ...turnaround, start: time })
    // Initial and post-cancellation sequences can outlive the available
    // geometry. Keep their stop lists, without making up a path or ETA.
    const orderOnly = roads && (!frame || previous)
    const loads = past.filter((e) => e.kind === 'load').length
    const manifests = orderOnly
      ? plan[id].slice(frame ? 1 : loads + 1)
      : forecast.flatMap((e) => (e.kind === 'load' && e.start > time ? [e.manifest] : []))
    const remaining = orderOnly
      ? [...plan[id].flat().filter((n) => onboard.includes(n)), ...manifests.flat()]
      : forecast.flatMap((e) =>
          e.kind === 'service' && e.start >= time && e.start >= (lock?.end ?? 0) - 1e-7 ? [e.id] : [],
        )
    const incomplete = Boolean(
      orderOnly && remaining.length > queued.filter((e) => e.kind === 'service').length,
    )
    const load = onboard.reduce((n, i) => n + jobs.get(i)!.demand, 0)
    return {
      id,
      xy,
      lock,
      onboard,
      load,
      lockedPoints,
      incomplete,
      remaining,
      manifests,
      executed,
      queued,
      changed: changed.includes(id),
      node,
    }
  })
  const count = (list: Iterable<number>, dynamic: boolean) =>
    [...list].filter((id) => Boolean(jobs.get(id)!.release) === dynamic).length
  const stats: Stats = {
    distance,
    requests_offered: jobs.size - initial.requests.length,
    accepted: accepted.size,
    rejected: rejected.size,
    completed: count(completed.keys(), true),
    canceled_after_accept: count(canceled, true),
    initial_completed: count(completed.keys(), false),
    initial_canceled: count(canceled, false),
    disrupted_stops: disrupted,
    active_vehicles: active,
  }
  feed.push({
    time: 0,
    title: 'Start of day',
    detail: `${initial.requests.length - 1} initial deliveries`,
  })
  feed.sort((a, b) => b.time - a.time || Number(!!b.decision) - Number(!!a.decision))
  const seconds = (kind: 'travel' | 'wait') =>
    trucks.reduce(
      (total, t) =>
        total + t.executed.reduce((n, a) => n + (a.kind === kind ? (a.end - a.start) * 60 : 0), 0),
      0,
    )
  return {
    road: !!roads,
    driveSeconds: seconds('travel'),
    waitSeconds: seconds('wait'),
    reload,
    time,
    close,
    view,
    exact,
    pending,
    jobs,
    trucks,
    completed,
    canceled,
    accepted,
    rejected,
    stats,
    batch,
    feed,
    finished: time === close,
  }
}
export function reconcile(day: Recording) {
  const { stats, driveSeconds, waitSeconds } = replay(day, {
    time: day.initial.spec.close,
    view: 'revised',
  })
  if (
    day.roads &&
    (Math.abs(driveSeconds - day.roads.driveSeconds) > 1e-6 ||
      Math.abs(waitSeconds - day.roads.waitSeconds) > 1e-6)
  )
    throw Error('Bremen driving or waiting time disagrees with recording.')
  for (const key of Object.keys(stats) as (keyof Stats)[]) {
    if (Math.abs(stats[key] - day.stats[key]) > 1e-7)
      throw Error(`Dispatch totals disagree with recording: ${key}.`)
  }
  return stats
}
export type Snapshot = ReturnType<typeof replay>
