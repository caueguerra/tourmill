import type { Travel, XY } from './recording.ts'

// Local equirectangular projection in meters, north up. Fixed reference near
// the depot; the camera never has to inspect unreleased orders to get a scale.
const radians = Math.PI / 180
const metersPerDegree = 6371000 * radians
const longitudeScale = metersPerDegree * Math.cos(53.075 * radians)
export function projectBremen([lon, lat]: XY): XY {
  return [(lon - 8.802) * longitudeScale, (53.075 - lat) * metersPerDegree]
}
export function isBremen(point: unknown): point is XY {
  return (
    Array.isArray(point) &&
    point.length === 2 &&
    point.every(Number.isFinite) &&
    point[0] >= 8.5 &&
    point[0] <= 9.1 &&
    point[1] >= 52.9 &&
    point[1] <= 53.25
  )
}

// Same radius and millimeter rounding as the directed graph builder.
function edgeMeters(a: XY, b: XY) {
  const h =
    Math.sin(((a[1] - b[1]) * radians) / 2) ** 2 +
    Math.cos(a[1] * radians) * Math.cos(b[1] * radians) * Math.sin(((a[0] - b[0]) * radians) / 2) ** 2
  return Math.round(12742000000 * Math.asin(Math.sqrt(h))) / 1000
}
export type RoadPath = {
  coordinates: XY[]
  times: number[]
  lengths: number[]
  duration: number
  meters: number
  points: string
}
export type Roads = {
  paths: Map<string, RoadPath>
  firstForecast: Map<string, number>
  driveSeconds: number
  waitSeconds: number
}
export const keyFor = (a: number, b: number) => `${a}:${b}`
export function indexPath(value: unknown): RoadPath {
  const { coordinates, edge_ms } = (value ?? {}) as { coordinates: XY[]; edge_ms: number[] }
  if (
    !Array.isArray(coordinates) ||
    !Array.isArray(edge_ms) ||
    coordinates.length < 2 ||
    coordinates.length > 50000 ||
    edge_ms.length !== coordinates.length - 1 ||
    !coordinates.every(isBremen)
  )
    throw Error('Invalid Bremen geometry: check longitude, latitude and edge count.')
  const times = [0],
    lengths = [0]
  for (const [i, ms] of edge_ms.entries()) {
    if (!Number.isSafeInteger(ms) || ms < 0 || ms > 86400000) throw Error('Invalid road edge duration.')
    times.push(times[i] + ms)
    lengths.push(lengths[i] + edgeMeters(coordinates[i], coordinates[i + 1]))
  }
  return {
    coordinates,
    times,
    lengths,
    duration: times.at(-1)!,
    meters: lengths.at(-1)!,
    points: polyline(coordinates),
  }
}
function polyline(points: XY[]) {
  return points
    .map((p) =>
      projectBremen(p)
        .map((n) => n.toFixed(2))
        .join(','),
    )
    .join(' ')
}

// Upper bound, so a zero-duration run never becomes a denominator. Snap
// minute-to-ms floating point noise at integer millisecond boundaries.
export function locate(path: RoadPath, elapsedMs: number) {
  const { coordinates, times, lengths, duration, meters } = path
  const ms = Math.abs(elapsedMs - Math.round(elapsedMs)) < 1e-6 ? Math.round(elapsedMs) : elapsedMs
  if (ms >= duration) return { edge: coordinates.length - 1, xy: coordinates.at(-1)!, meters }
  if (ms < 0) return { edge: 0, xy: coordinates[0], meters: 0 }
  let lo = 0,
    hi = times.length - 1
  while (lo + 1 < hi) {
    const mid = (lo + hi) >>> 1
    if (times[mid] <= ms) lo = mid
    else hi = mid
  }
  const t = (ms - times[lo]) / (times[hi] - times[lo]),
    a = coordinates[lo],
    b = coordinates[hi]
  const xy: XY = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
  return { edge: lo, xy, meters: lengths[lo] + t * (lengths[hi] - lengths[lo]) }
}
export function progress(roads: Roads, leg: Travel, time: number) {
  const path = roads.paths.get(keyFor(leg.origin, leg.dest))!
  if (time >= leg.end)
    return { xy: path.coordinates.at(-1)!, meters: leg.distance, driven: path.points, locked: '' }
  const { edge, xy, meters } = locate(path, (time - leg.start) * 60000)
  return {
    xy,
    meters,
    driven: polyline([...path.coordinates.slice(0, edge + 1), xy]),
    locked: polyline([xy, ...path.coordinates.slice(edge + 1)]),
  }
}
