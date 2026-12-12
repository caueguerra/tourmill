import type { Point } from './scenario.ts'

export type Window = { ready: number; due: number }
export type Delivery = Point & Window & { service: number }
export type TimedInput = {
  preset: number
  seed: number
  fleet: number
  capacity: number
  points: Delivery[]
}
export const timedPresets = ['Morning rounds', 'Midday express', 'Harbor shifts']
export const noPlan = 'No feasible plan found within 1 s'

function integer(n: number, min: number, max: number) {
  return Number.isInteger(n) && n >= min && n <= max
}
export function validateTimed(value: unknown): TimedInput {
  const s = value as TimedInput
  if (
    !s ||
    !integer(s.preset, 0, timedPresets.length - 1) ||
    !integer(s.seed, 0, 999999999) ||
    !integer(s.fleet, 1, 25) ||
    !integer(s.capacity, 1, 250) ||
    !Array.isArray(s.points) ||
    !integer(s.points.length, 2, 101)
  )
    throw Error('Check fleet (1–25), capacity (1–250), seed and delivery count (1–100).')
  let payload = 0
  const points = Array.from(s.points, (p, i) => {
    if (
      !p ||
      !integer(p.x, 0, 200) ||
      !integer(p.y, 0, 200) ||
      !integer(p.ready, 0, 1440) ||
      !integer(p.due, p.ready, 1440) ||
      !integer(p.service, 0, 90) ||
      !integer(p.demand, 0, s.capacity) ||
      (i === 0
        ? p.demand !== 0 || p.service !== 0 || p.ready === p.due
        : p.demand === 0 || p.ready < s.points[0].ready || p.due > s.points[0].due)
    )
      throw Error(`Invalid coordinates, demand, service or window at stop ${i}.`)
    payload += p.demand
    const { x, y, demand, ready, due, service } = p
    return { x, y, demand, ready, due, service }
  })
  if (payload > s.fleet * s.capacity) throw Error('Total demand exceeds the available fleet capacity.')
  return { preset: s.preset, seed: s.seed, capacity: s.capacity, fleet: s.fleet, points }
}

// Each spoke is a known feasible out-and-back tour. Derive windows from its
// forward schedule, including a few appointments that require waiting.
export function rounds(preset = 0): TimedInput {
  const depot = { x: 100, y: 100, demand: 0, ready: 0, due: 360, service: 0 }
  const points = [depot]
  const groups = [5, 4, 6][preset]
  for (let i = 0; i < groups; i++) {
    let last = depot,
      time = 0
    const angle = (2 * Math.PI * i) / groups - 2.68 + preset * 0.27
    for (const [j, [r, side]] of [
      [32, -10],
      [58, -21],
      [76, -5],
      [67, 17],
      [43, 21],
      [24, 8],
    ].entries()) {
      const x = Math.round(100 + r * Math.cos(angle) - side * Math.sin(angle))
      const y = Math.round(100 + 0.74 * (r * Math.sin(angle) + side * Math.cos(angle)))
      const arrival = time + Math.hypot(last.x - x, last.y - y)
      const ready = Math.max(0, Math.floor(arrival) + (j === 1 ? 16 + i * 3 : j === 4 ? 12 : -22))
      const service = 9 + ((j * 3 + i + preset) % 7)
      const due = Math.ceil(Math.max(arrival, ready)) + (preset === 1 ? 20 : 38)
      last = { x, y, demand: 4 + ((i + j) % 3), ready, due, service }
      points.push(last)
      time = Math.max(arrival, ready) + service
    }
  }
  return validateTimed({ points, preset, seed: 23, capacity: 34, fleet: groups + 2 })
}

export function editWindow(input: TimedInput, id: number, range: Window): TimedInput {
  return {
    ...input,
    points: input.points.map((p, i) => (i === id ? { ...p, ready: range.ready, due: range.due } : p)),
  }
}
export function timedHash(s: TimedInput) {
  const rows = s.points.map((p) => [p.x, p.y, p.demand, p.ready, p.due, p.service].join(',')).join(';')
  return `#tw2.${s.preset}.${s.seed}.${s.capacity}.${s.fleet}.${rows}`
}
export function readTimed(hash: string): TimedInput {
  if (hash.length > 3000 || !/^#tw2(?:\.\d+){4}\.[0-9,;]+$/.test(hash))
    throw Error('Malformed schedule link.')
  const [, preset, seed, capacity, fleet, rows] = hash.split('.')
  const points = rows.split(';').map((row) => {
    if (!/^\d+(,\d+){5}$/.test(row)) throw Error('Incomplete appointment.')
    const [x, y, demand, ready, due, service] = row.split(',').map(Number)
    return { x, y, demand, ready, due, service }
  })
  return validateTimed({ preset: +preset, seed: +seed, capacity: +capacity, fleet: +fleet, points })
}
