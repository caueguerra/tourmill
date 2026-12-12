import { quoted, type Day, type Order } from './economics.ts'
import type { Plan } from './recording.ts'

export function assignment(plan: Plan, id: number) {
  return plan.findIndex((trips) => trips.some((trip) => trip.includes(id)))
}
export function verdict(day: Day, id: number) {
  const job = day.orders[id]
  if (!job.release) return 'Initial'
  const d = day.decisions[day.events.findIndex((b) => b.time === job.release)]
  return d.external.includes(id)
    ? 'Courier'
    : d.declined.includes(id)
      ? 'Declined'
      : `Van ${assignment(d.plan, id) + 1}`
}
export function differences(base: Day, day: Day) {
  return day.orders
    .filter((j) => j.release > 0)
    .flatMap((j) => {
      const from = verdict(base, j.id),
        to = verdict(day, j.id)
      return from === to ? [] : [{ id: j.id, time: j.release, from, to }]
    })
    .sort((a, b) => {
      const rank = (c: typeof a) =>
        [c.from, c.to].includes('Declined') ? 0 : [c.from, c.to].includes('Courier') ? 1 : 2
      return rank(a) - rank(b) || a.time - b.time
    })
}
// This view model deliberately has no ledger. The end-of-day UI is the only
// consumer of realized charges, cancellations, completion and service totals.
export function snapshot(day: Day, time: number, pending: boolean) {
  const index = day.events.findIndex((b) => b.time === time)
  const batch = day.events[index]
  const decision = batch && !pending ? day.decisions[index] : undefined
  const plan = decision?.plan ?? day.before[index] ?? day.initial
  const arrivals = (batch?.arrivals ?? []).map((job) => ({
    job,
    quote: quoted(job, day.settings.percent),
    action: decision ? verdict(day, job.id) : undefined,
  }))
  const vans = plan.map((trips, driver) => {
    const log = day.executed[driver].filter(
      (e) =>
        e.start < time ||
        (e.start === time && (!pending || e.kind === 'service' || e.kind === 'unload')),
    )
    const last = log.at(-1)
    const lock = last && last.end > time ? last : undefined
    let node = 0,
      cargo: number[] = []
    for (const a of log) {
      if (a.kind === 'load') cargo = [...a.manifest]
      if (a.kind === 'unload') cargo = []
      if (a.kind === 'travel') node = a.dest
      if (a.kind === 'service') cargo = cargo.filter((id) => id !== a.id)
    }
    const status =
      lock?.kind === 'travel'
        ? `Driving to ${node ? '#' + node : 'depot'} · locked`
        : lock?.kind === 'service'
          ? `Serving #${lock.id} · locked`
          : last?.kind === 'unload' && last.end + 5 > time
            ? 'Reloading'
            : node
              ? `Waiting at #${node}`
              : 'At depot'
    // A load that starts on this tick has become the onboard trip, not a
    // second pickup after the committed outbound leg.
    const loaded = log.find((e) => e.kind === 'load' && e.start === time)
    const suffix = loaded && trips[0].length === 0 ? trips.slice(1) : trips
    return { driver, status, lock, cargo, node, trips: suffix }
  })
  const ids = new Set([
    0,
    ...plan.flat(2),
    ...arrivals.map((a) => a.job.id),
    ...vans.flatMap((v) => [v.node, ...v.cargo, ...(v.lock?.kind === 'travel' ? [v.lock.origin] : [])]),
  ])
  const locations = new Map<number, Order>()
  for (const id of ids) locations.set(id, day.orders[id])
  return {
    time,
    arrivals,
    slots: batch?.slots ?? 0,
    used: decision?.external.length,
    ms: decision?.ms,
    plan,
    vans,
    locations,
  }
}
export type Snapshot = ReturnType<typeof snapshot>
