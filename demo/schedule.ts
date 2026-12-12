import type { TimedInput } from './windows.ts'
import { identify, type Vehicle } from './vehicles.ts'

const epsilon = 1e-9
export type Visit = {
  from: number
  stop: number
  leave: number
  arrival: number
  start: number
  depart: number
  wait: number
  travel: number
  slack: number
}
export type Duty = Vehicle & { visits: Visit[]; waiting: number; service: number; returned: number }
export type Schedule = {
  input: TimedInput
  routes: Duty[]
  distance: number
  waiting: number
  service: number
  returned: number
}
export type Solved = Schedule & { elapsed: number; first: number; moves: number; latency: number }

// Also used to preview an edit on the old stop order. Negative slack is
// allowed here, but never in an accepted schedule.
export function trace({ points, capacity }: TimedInput, stops: number[]) {
  let time = points[0].ready,
    from = 0,
    load = 0,
    waiting = 0,
    distance = 0,
    service = 0
  const visits = [...stops, 0].map((stop) => {
    const a = points[from],
      b = points[stop]
    const travel = Math.hypot(b.x - a.x, b.y - a.y)
    const arrival = time + travel,
      start = Math.max(arrival, b.ready),
      depart = start + b.service
    const visit = {
      from,
      stop,
      leave: time,
      arrival,
      start,
      depart,
      travel,
      wait: start - arrival,
      slack: b.due - start,
    }
    load += b.demand
    waiting += visit.wait
    service += b.service
    distance += travel
    if (load > capacity) throw Error('Schedule exceeds capacity.')
    time = depart
    from = stop
    return visit
  })
  return { visits, load, distance, stops, waiting, service, returned: time }
}
export function verifySchedule(input: TimedInput, paths: number[][], prior?: Schedule): Schedule {
  if (!paths.length || paths.length > input.fleet) throw Error('Invalid dispatched fleet size.')
  const seen = new Set<number>()
  const verified = paths.map((path) => {
    if (path.length < 3 || path[0] !== 0 || path.at(-1) !== 0)
      throw Error('Missing depot or empty route.')
    const stops = path.slice(1, -1)
    for (const id of stops) {
      if (!Number.isInteger(id) || id < 1 || id >= input.points.length || seen.has(id))
        throw Error('Invalid or duplicate delivery.')
      seen.add(id)
    }
    const route = trace(input, stops)
    for (const v of route.visits)
      if (v.start > input.points[v.stop].due + epsilon)
        throw Error(v.stop ? `Late service at ${v.stop}.` : 'Late depot return.')
    return route
  })
  if (seen.size !== input.points.length - 1) throw Error('Missing deliveries.')
  const routes = identify({ routes: verified }, input, prior?.routes, prior?.input)
  const total = (k: 'distance' | 'waiting' | 'service') => routes.reduce((n, r) => n + r[k], 0)
  return {
    input,
    routes,
    distance: total('distance'),
    waiting: total('waiting'),
    service: total('service'),
    returned: Math.max(...routes.map((r) => r.returned)),
  }
}
export function parseTimed(input: TimedInput, text: string, prior?: Schedule): Solved {
  const lines = text.replace(/\r?\n$/, '').split(/\r?\n/)
  const invalid = () => Error('Invalid VRPTW response. Check the local solver version.')
  if (lines.shift() !== 'READY' || lines.pop() !== 'END') throw invalid()
  const header = /^(\d+) (\d+) (\d+) -1$/.exec(lines.shift() ?? '')
  if (!header) throw invalid()
  const [ns, first, moves] = header.slice(1).map(Number)
  if (![ns, first, moves].every(Number.isSafeInteger) || first > ns) throw invalid()
  const paths = lines.map((line) => {
    if (!/^0( [1-9]\d*)+ 0$/.test(line)) throw invalid()
    return line.split(' ').map(Number)
  })
  return {
    ...verifySchedule(input, paths, prior),
    elapsed: ns / 1e6,
    first: first / 1e6,
    moves,
    latency: 0,
  }
}

export function position(input: TimedInput, route: Duty, time: number) {
  const v = route.visits.find((v) => v.depart > time)
  if (!v) return input.points[0]
  const a = input.points[v.from],
    b = input.points[v.stop]
  const t = v.travel ? Math.max(0, Math.min(1, (time - v.leave) / v.travel)) : 1
  return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t }
}

// Store verified snapshots, not just inputs: undo/redo must not launch a
// different wall-clock solve and silently change the plan being compared.
export type History = { past: Solved[]; current?: Solved; future: Solved[] }
export function accepted(history: History, plan: Solved): History {
  return {
    past: history.current ? [...history.past.slice(-49), history.current] : [],
    current: plan,
    future: [],
  }
}
export function step(history: History, undo: boolean): History {
  const { past, current, future } = history
  if (!current) return history
  if (undo && past.length)
    return { past: past.slice(0, -1), current: past.at(-1), future: [current, ...future] }
  if (!undo && future.length)
    return { past: [...past, current], current: future[0], future: future.slice(1) }
  return history
}
