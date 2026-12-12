export const presets = ['Downtown clusters', 'Scattered suburbs', 'Tight capacity', 'Off-center depot']
export const budgets = [50, 100, 250, 500, 1000]
export const limit = 10_000
export type Point = { x: number; y: number; demand: number }
export type Scenario = {
  preset: number
  seed: number
  budget: number
  capacity: number
  points: Point[]
}

function between(x: number, min: number, max: number) {
  return Number.isInteger(x) && x >= min && x <= max
}

export function validate(value: unknown): Scenario {
  const s = value as Scenario
  if (
    !s ||
    !between(s.preset, 0, presets.length - 1) ||
    !between(s.seed, 0, 999999999) ||
    !budgets.includes(s.budget) ||
    !between(s.capacity, 1, 999) ||
    !Array.isArray(s.points) ||
    !between(s.points.length, 21, 401)
  )
    throw Error('Check the preset, seed, budget, capacity and delivery count.')
  const points = Array.from(s.points, (p, i) => {
    if (
      !p ||
      !between(p.x, -limit, limit) ||
      !between(p.y, -limit, limit) ||
      !(i ? between(p.demand, 1, s.capacity) : p.demand === 0)
    ) {
      throw Error(`Invalid stop ${i}. Check coordinates and demand against capacity.`)
    }
    return { x: p.x, y: p.y, demand: p.demand }
  })
  return { preset: s.preset, budget: s.budget, capacity: s.capacity, seed: s.seed, points }
}

// Interleave clusters so increasing the count preserves the generated prefix.
export function generate(
  preset = 0,
  seed = 23,
  count = 100,
  budget = 100,
  capacity = preset === 2 ? 32 : 60,
): Scenario {
  let state = seed
  const random = () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return state / 4294967296
  }
  const centers = [
    [-330, -185],
    [-70, -225],
    [215, -210],
    [364, -35],
    [292, 190],
    [52, 212],
    [-215, 202],
    [-390, 40],
  ]
  const points: Point[] = [{ x: preset === 3 ? -515 : 0, y: preset === 3 ? 82 : 0, demand: 0 }]
  for (let i = 0; i < count; i++) {
    const [cx, cy] = centers[i % centers.length]
    let x: number,
      y: number,
      attempts = 0
    do {
      const angle = random() * 2 * Math.PI,
        r = Math.sqrt(random())
      const spread = random() < 0.18 ? 1.48 : 1
      x = Math.round(preset === 1 ? random() * 940 - 470 : cx + 136 * r * Math.cos(angle) * spread)
      y = Math.round(preset === 1 ? random() * 640 - 320 : cy + 103 * r * Math.sin(angle) * spread)
    } while (++attempts < 60 && points.some((p) => Math.hypot(x - p.x, y - p.y) < 32))
    points.push({ x, y, demand: 1 + Math.floor(random() * Math.min(8, capacity)) })
  }
  return validate({ preset, seed, budget, capacity, points })
}

// Six bytes per point; even hand-edited 400-stop plans fit in a short fragment.
export function encode(s: Scenario) {
  const bytes = new Uint8Array(s.points.length * 6)
  const view = new DataView(bytes.buffer)
  s.points.forEach(({ x, y, demand }, i) => {
    view.setInt16(i * 6, x)
    view.setInt16(i * 6 + 2, y)
    view.setUint16(i * 6 + 4, demand)
  })
  return `#v1.${s.preset}.${s.seed}.${s.capacity}.${s.budget}.${btoa(String.fromCharCode(...bytes))
    .replaceAll('+', '-')
    .replaceAll('/', '_')}`
}

export function decode(hash: string): Scenario {
  if (hash.length > 3300 || !/^#v1(?:\.\d+){4}\.[\w-]+$/.test(hash))
    throw Error('Malformed scenario link.')
  const [, preset, seed, capacity, budget, data] = hash.split('.')
  const bytes = Uint8Array.from(atob(data.replaceAll('-', '+').replaceAll('_', '/')), (c) =>
    c.charCodeAt(0),
  )
  if (bytes.length % 6 !== 0) throw Error('Incomplete scenario link.')
  const view = new DataView(bytes.buffer)
  const points = Array.from({ length: bytes.length / 6 }, (_, i) => ({
    x: view.getInt16(i * 6),
    y: view.getInt16(i * 6 + 2),
    demand: view.getUint16(i * 6 + 4),
  }))
  return validate({ preset: +preset, seed: +seed, capacity: +capacity, budget: +budget, points })
}
