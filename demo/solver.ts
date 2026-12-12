import { parseTimed, type Schedule } from './schedule.ts'
import { noPlan, type TimedInput } from './windows.ts'
import type { Scenario } from './scenario.ts'

export type Route = { stops: number[]; load: number; distance: number }
export type Plan = { routes: Route[]; cost: number }
export type Result = {
  before: Plan
  after: Plan
  elapsed: number
  latency: number
  moves: number
  first: number
  best: number
}
export type Solver = (input: Scenario, signal: AbortSignal) => Promise<Result>

export function checkPlan({ points, capacity }: Scenario, paths: number[][]): Plan {
  const visited = new Set<number>()
  const routes = paths.map((path) => {
    if (path.length < 3 || path[0] !== 0 || path.at(-1) !== 0)
      throw Error('Missing depot leg or empty route.')
    const stops = path.slice(1, -1)
    let load = 0,
      distance = 0
    for (const id of stops) {
      if (!Number.isInteger(id) || !id || !points[id] || visited.has(id))
        throw Error('Invalid or duplicate delivery.')
      visited.add(id)
      load += points[id].demand
    }
    if (load > capacity) throw Error('Vehicle over capacity.')
    for (let i = 1; i < path.length; i++) {
      const a = points[path[i - 1]],
        b = points[path[i]]
      distance += Math.round(Math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2))
    }
    return { stops, load, distance }
  })
  if (visited.size !== points.length - 1) throw Error('Missing deliveries.')
  return { routes, cost: routes.reduce((sum, r) => sum + r.distance, 0) }
}

export function parse(s: Scenario, text: string): Result {
  const lines = text.trim().split(/\r?\n/)
  const invalid = () => Error('Invalid Tourmill response. Rebuild the local solver.')
  if (lines.shift() !== 'READY' || lines.pop() !== 'END') throw invalid()
  const numbers = (line: string) => {
    if (!/^\d+( +\d+)*$/.test(line)) throw invalid()
    const values = line.split(/ +/).map(Number)
    if (!values.every(Number.isSafeInteger)) throw invalid()
    return values
  }
  const stats = numbers(lines.shift() ?? '')
  const split = lines.indexOf('INITIAL')
  if (stats.length !== 5 || split < 1) throw invalid()
  const [elapsed, moves, first, best, cost] = stats
  if (first > best || best > elapsed) throw invalid()
  const after = checkPlan(s, lines.slice(0, split).map(numbers))
  const before = checkPlan(s, lines.slice(split + 1).map(numbers))
  if (after.cost !== cost) throw Error('Distance disagrees with Rust. Check the solver version.')
  return {
    before,
    after,
    elapsed: elapsed / 1e6,
    moves,
    first: first / 1e6,
    best: best / 1e6,
    latency: 0,
  }
}

export async function solveTimed(input: TimedInput, signal: AbortSignal, prior?: Schedule) {
  const start = performance.now()
  const text = await request('/solve/windows', input, signal)
  const elapsed = performance.now() - start
  return { ...parseTimed(input, text, prior), latency: elapsed }
}

async function request(path: string, input: Scenario | TimedInput, signal: AbortSignal) {
  const response = await fetch(path, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  if (response.status === 204 && path === '/solve/windows') throw Error(noPlan)
  const text = await response.text()
  if (!response.ok) throw Error(text || `Solver returned ${response.status}. Restart npm start.`)
  return text
}

export const nativeSolve: Solver = async (input, signal) => {
  const start = performance.now()
  const result = parse(input, await request('/solve', input, signal))
  result.latency = performance.now() - start
  return result
}

// Invalidate synchronously, even when a transport ignores abort or a debounce is pending.
export function latest() {
  let controller: AbortController | undefined
  function cancel() {
    controller?.abort()
    controller = undefined
  }
  async function run<T>(
    task: (signal: AbortSignal) => Promise<T>,
    accept: (value: T) => void,
    fail: (error: Error) => void,
  ) {
    cancel()
    const { signal } = (controller = new AbortController())
    try {
      const value = await task(signal)
      if (!signal.aborted) accept(value)
    } catch (error) {
      if (!signal.aborted) fail(error as Error)
    }
  }
  return { cancel, run }
}

export function saving(before: number, after: number) {
  if (before === after) return 'No change'
  const difference = Math.abs(before - after)
  const amount = before ? `${((difference * 100) / before).toFixed(1)}%` : `${difference} units`
  return `${amount} ${before > after ? 'shorter' : 'longer'}`
}
