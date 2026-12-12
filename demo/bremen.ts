import { checkTimelineShape, validateTimeline, type Recording, type Stats } from './recording.ts'
import { indexPath, keyFor, type Roads } from './roads.ts'

const units = {
  xy: 'WGS84 longitude, latitude degrees',
  time: 'minutes',
  distance: 'meters',
  latency_ms: 'ms',
  edge_ms: 'ms',
}
const counts = [
  'requests_offered',
  'accepted',
  'rejected',
  'completed',
  'canceled_after_accept',
  'initial_completed',
  'initial_canceled',
  'disrupted_stops',
  'active_vehicles',
] as const

export function readBremen(value: unknown): Recording {
  const raw = value as {
    version: string
    day: string
    seed: number
    units: Record<string, string>
    attribution: string
    geometry: Record<string, unknown>
    stats: Record<string, number>
  }
  if (raw?.version !== 'tourmill.road.v1')
    throw Error('Unsupported Bremen recording. Expected tourmill.road.v1.')
  if (
    raw.day !== 'dev-02' ||
    raw.seed !== 3217 ||
    typeof raw.attribution !== 'string' ||
    !raw.attribution.includes('OpenStreetMap') ||
    Object.entries(units).some(([k, v]) => raw.units?.[k] !== v)
  )
    throw Error('Unexpected road recording, attribution or units.')
  if (
    !raw.stats ||
    counts.some((k) => !Number.isSafeInteger(raw.stats[k]) || raw.stats[k] < 0) ||
    ['meters', 'drive_seconds', 'wait_seconds'].some(
      (k) => !Number.isFinite(raw.stats[k]) || raw.stats[k] < 0,
    )
  )
    throw Error('Invalid Bremen totals.')
  if (
    !raw.geometry ||
    typeof raw.geometry !== 'object' ||
    Array.isArray(raw.geometry) ||
    Object.keys(raw.geometry).length > 4096
  )
    throw Error('Missing or invalid road geometry.')
  checkTimelineShape(value)
  const jobs = new Map(
    [...value.initial.requests, ...value.frames.flatMap((f) => f.arrivals)].map((j) => [j.id, j]),
  )
  const roads: Roads = {
    paths: new Map(),
    firstForecast: new Map(),
    driveSeconds: raw.stats.drive_seconds,
    waitSeconds: raw.stats.wait_seconds,
  }
  for (const [key, data] of Object.entries(raw.geometry)) {
    const [a, b] = key.split(':').map(Number)
    const path = indexPath(data)
    if (
      key !== keyFor(a, b) ||
      jobs.get(a)?.xy.join() !== path.coordinates[0].join() ||
      jobs.get(b)?.xy.join() !== path.coordinates.at(-1)!.join()
    )
      throw Error(`Wrong directed path endpoints: ${key}.`)
    roads.paths.set(key, path)
  }
  // A stored path is not necessarily public at the current clock. Before a
  // decision only a *prior* forecast can supply geometry for its old plan.
  const canceled: number[] = []
  const frames = value.frames.map((f) => {
    canceled.push(...f.canceled)
    for (const e of f.schedule.flat())
      if (e.kind === 'travel' && e.geometry && !roads.firstForecast.has(e.geometry))
        roads.firstForecast.set(e.geometry, f.time)
    return { ...f, canceled_to_date: [...canceled] }
  })
  const completed_ids = value.executed.flatMap((row) =>
    row.flatMap((e) => (e.kind === 'service' ? [e.id] : [])),
  )
  const stats = { distance: raw.stats.meters } as Stats
  for (const key of counts) stats[key] = raw.stats[key]
  const day = validateTimeline({ ...value, frames, completed_ids, stats, roads })
  if (completed_ids.length + new Set(canceled).size + day.stats.rejected !== jobs.size - 1)
    throw Error('Unaccounted Bremen orders.')
  return day
}
