import type { Route, Result } from './solver.ts'
import type { Scenario } from './scenario.ts'

export const colors = [
  '#3473d5',
  '#e47825',
  '#008e80',
  '#9060bf',
  '#dc5053',
  '#159ab6',
  '#cb8c0a',
  '#ce528c',
  '#577f2a',
  '#5058ab',
]
export const fmt = (value: number) => value.toLocaleString('en-US')
export const tag = (id: number) => `V${String(id + 1).padStart(2, '0')}`
export type Vehicle = Route & { id: number; color: string }
export type Snapshot = { input: Scenario; result: Result; after: Vehicle[]; before: Vehicle[] }

// Prefer the largest shared stop sets first. Index shifts after removal are
// handled by matching the unchanged point objects in adjacent edits.
export function identify<T extends Route>(
  plan: { routes: T[] },
  input: Pick<Scenario, 'points'>,
  previous?: Vehicle[],
  priorInput?: Pick<Scenario, 'points'>,
): (T & Vehicle)[] {
  const owners = new Map<number, number>()
  const positions = new Map(input.points.map((p, i) => [p, i]))
  previous?.forEach((v) =>
    v.stops.forEach((i) => {
      const old = priorInput?.points[i]
      const current = old && positions.get(old)
      if (current !== undefined) owners.set(current, v.id)
      else if (priorInput?.points.length === input.points.length) owners.set(i, v.id)
    }),
  )
  const pairs = plan.routes.flatMap((route, index) => {
    const counts = new Map<number, number>()
    for (const stop of route.stops) {
      const id = owners.get(stop)
      if (id !== undefined) counts.set(id, (counts.get(id) ?? 0) + 1)
    }
    return Array.from(counts, ([id, count]) => ({ id, count, index }))
  })
  const assigned = new Map<number, number>(),
    used = new Set<number>()
  for (const { id, index } of pairs.sort((a, b) => b.count - a.count)) {
    if (id < plan.routes.length && !assigned.has(index) && !used.has(id)) {
      assigned.set(index, id)
      used.add(id)
    }
  }
  const angle = (route: Route) => {
    const { x, y } = input.points[0]
    let dx = 0,
      dy = 0
    for (const i of route.stops) {
      dx += input.points[i].x - x
      dy += input.points[i].y - y
    }
    return Math.atan2(dy, dx)
  }
  let next = 0
  return plan.routes
    .map((route, index) => ({ route, index, angle: angle(route) }))
    .sort((a, b) => a.angle - b.angle)
    .map(({ route, index }) => {
      while (used.has(next)) next++
      const id = assigned.get(index) ?? next++
      return { ...route, id, color: colors[id % colors.length] }
    })
    .sort((a, b) => a.id - b.id)
}

export function snapshot(input: Scenario, result: Result, previous?: Snapshot): Snapshot {
  const related = previous?.input.preset === input.preset && previous.input.seed === input.seed
  const after = identify(result.after, input, related ? previous.after : undefined, previous?.input)
  return { input, result, after, before: identify(result.before, input, after, input) }
}
