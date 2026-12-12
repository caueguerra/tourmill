import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Clock3,
  LockKeyhole,
  RotateCcw,
  Truck,
  X,
} from 'lucide-react'
import { colors } from './vehicles.ts'
import { Header, copyScenario, type ModeProps } from './header.tsx'
import { latest } from './solver.ts'
import { bill, recorded, readRuns, dollars, signed, type Day, type Totals } from './economics.ts'
import {
  defaults,
  bounds,
  econHash,
  readEconHash,
  times,
  policies,
  type Inputs,
  type Page,
  type Policy,
  type ScenarioLink,
} from './econ-settings.ts'
import { snapshot, differences, assignment, verdict, type Snapshot } from './econ-snapshot.ts'

const ready = document.querySelector('meta[name="economic-engine"]')?.getAttribute('content') === 'ready'
const categories = ['recorded', 'reprice', 'rerun'] as const
const names = { recorded: 'Recording', reprice: 'Reprice decisions', rerun: 'Re-run dispatch' }
const tone = (choice?: string) =>
  choice?.startsWith('Van')
    ? 'van'
    : choice === 'Courier'
      ? 'courier'
      : choice === 'Declined'
        ? 'decline'
        : 'pending-action'
const timeText = (t: number) => `${Number(t.toFixed(2))} min`
const ratio = (n: number, d: number) => `${n} / ${d}`
function load(hash: string) {
  try {
    return { link: readEconHash(hash), error: '' }
  } catch {
    return { link: readEconHash(''), error: 'Invalid economics link. Restored the recording.' }
  }
}
type Pair = { base: Day; day: Day; latency: number }
const original = { base: recorded, day: recorded, latency: 0 }

type PickProps = {
  s: Snapshot
  selected: number
  pick: (n: number) => void
  van: number
  selectVan: (id: number) => void
}
function Schematic({ s, selected, pick, van, selectVan }: PickProps) {
  const depot = s.locations.get(0)!.xy
  function pos(id: number) {
    const [x, y] = s.locations.get(id)!.xy
    return [(x - depot[0]) * 86800, (depot[1] - y) * 111195]
  }
  const points = [...s.locations.keys()].map(pos)
  const bound = (i: number) => [
    Math.min(...points.map((p) => p[i])),
    Math.max(...points.map((p) => p[i])),
  ]
  const [l, r] = bound(0),
    [t, b] = bound(1)
  // Spread the endpoints across the diagram. Connectors show order, not scale.
  const sx = 540 / Math.max(1, r - l),
    sy = 184 / Math.max(1, b - t)
  const labels: { x: number; y: number }[] = []
  function labelOffset(x: number, y: number) {
    for (const [dx, dy] of [
      [0, -17],
      [0, 24],
      [26, -5],
      [-26, -5],
      [0, -34],
      [0, 40],
      [32, 20],
      [32, -20],
      [-32, -20],
      [52, 0],
      [-52, 0],
      [26, 40],
      [-26, 40],
      [-32, 20],
    ]) {
      const u = x + dx,
        v = y + dy
      if (
        u > 18 &&
        u < 632 &&
        v >= 10 &&
        v < 246 &&
        labels.every((p) => Math.abs(p.x - u) > 35 || Math.abs(p.y - v) > 14) &&
        [...s.locations.keys()].every((id) => {
          const [a, b] = xy(id)
          return Math.abs(u - a) > 23 || Math.abs(v - 4 - b) > 12
        })
      ) {
        labels.push({ x: u, y: v })
        return [dx, dy]
      }
    }
    return [0, -17]
  }
  const xy = (id: number) => {
    const [x, y] = pos(id)
    return [325 + (x - (l + r) / 2) * sx, 125 + (y - (t + b) / 2) * sy]
  }
  const offers = s.arrivals.map((a) => a.job.id)
  return (
    <section className="scheme">
      <div className="between">
        <h2>Washington, DC</h2>
        <span>Schematic · not street paths</span>
      </div>
      <svg viewBox="0 0 650 250" aria-label="Schematic of delivery endpoints and assigned routes">
        {s.vans.map((v) => {
          const id = v.driver,
            color = colors[id],
            hot = van === id
          const path = [v.node, ...v.trips.flatMap((trip) => [...trip, 0])]
            .filter((n, k, a) => n !== a[k - 1])
            .map((n) => xy(n).join(','))
            .join(' ')
          return (
            <g
              key={id}
              data-van={id}
              stroke={color}
              fill="none"
              opacity={hot || van < 0 ? 1 : 0.42}
              onClick={() => selectVan(id)}
            >
              <title>
                Van {id + 1} · {v.status}
              </title>
              <polyline points={path} strokeWidth="10" stroke="transparent" />
              <polyline
                points={path}
                strokeWidth={hot ? 3.5 : 2.3}
                strokeDasharray="6 4"
                strokeLinejoin="round"
              />
              {v.lock?.kind === 'travel' && (
                <polyline
                  points={[v.lock.origin, v.node].map((n) => xy(n).join(',')).join(' ')}
                  strokeWidth="4"
                />
              )}
            </g>
          )
        })}
        {[...s.locations.values()]
          .sort((a, b) => Number(a.id === selected) - Number(b.id === selected))
          .map((j) => {
            const id = j.id,
              offer = offers.includes(id),
              choice = s.arrivals.find((a) => a.job.id === id)?.action,
              driver = assignment(s.plan, id)
            const color =
              driver >= 0
                ? colors[driver]
                : choice === 'Courier'
                  ? '#b07715'
                  : choice === 'Declined'
                    ? '#ba5144'
                    : '#334942'
            const [x, y] = xy(id),
              [dx, dy] = offer ? labelOffset(x, y) : [0, 0]
            return (
              <g
                key={id}
                transform={`translate(${x},${y})`}
                data-econ-order={id}
                onClick={() => (offer ? pick(id) : driver >= 0 ? selectVan(driver) : null)}
              >
                <title>
                  {id
                    ? `#${id} · ${choice ?? (offer ? 'Incoming' : driver >= 0 ? 'Van ' + (driver + 1) : 'Existing stop')}`
                    : 'Depot'}
                </title>
                {selected === id && <circle r="15" fill="white" stroke={color} strokeWidth="2" />}
                {!id ? (
                  <rect
                    x="-9"
                    y="-9"
                    width="18"
                    height="18"
                    rx="4"
                    fill="#263731"
                    stroke="white"
                    strokeWidth="2"
                  />
                ) : offer ? (
                  <rect
                    x="-7"
                    y="-7"
                    width="14"
                    height="14"
                    rx="3"
                    transform="rotate(45)"
                    fill={color}
                    stroke="white"
                    strokeWidth="2"
                  />
                ) : (
                  <circle r="5" fill={color} stroke="white" strokeWidth="1.4" />
                )}
                {offer && (
                  <text
                    x={dx}
                    y={dy}
                    textAnchor="middle"
                    stroke="#fafaf6"
                    strokeWidth="4"
                    paintOrder="stroke"
                    fill="#25352e"
                    fontWeight="640"
                    fontSize="12"
                  >
                    #{id}
                  </text>
                )}
              </g>
            )
          })}
      </svg>
      <div className="vans">
        {s.vans.map((v) => (
          <button
            key={v.driver}
            onClick={() => selectVan(v.driver)}
            title={v.status}
            aria-pressed={van === v.driver}
          >
            <i style={{ background: colors[v.driver] }} />V{v.driver + 1}
            {v.lock && <LockKeyhole />}
          </button>
        ))}
      </div>
      <div className="credit">
        <span>◇ New · Dashed plan · Solid committed leg</span>
        <a target="_blank" rel="noreferrer" href="https://www.openstreetmap.org/copyright">
          © OpenStreetMap contributors · ODbL
        </a>
      </div>
    </section>
  )
}
function Orders({ s, selected, pick, van, selectVan }: PickProps) {
  const selectedVan = s.vans[van]
  return (
    <section className="econ-orders">
      <div className="between">
        <h2>{s.arrivals.length ? `${s.arrivals.length} incoming orders` : 'Initial commitments'}</h2>
        {s.ms !== undefined && (
          <span>
            <Clock3 /> Decision {s.ms.toFixed(3)} ms
          </span>
        )}
      </div>
      {s.arrivals.length > 0 && (
        <>
          <div className="econ-row row-heading">
            <span>Order</span>
            <span>Margin</span>
            <span>Window · min</span>
            <span>Quote</span>
            <span>Decision</span>
          </div>
          {s.arrivals.map(({ job: j, action, quote }) => (
            <button
              key={j.id}
              data-job={j.id}
              className="econ-row"
              aria-pressed={selected === j.id}
              onClick={() => pick(j.id)}
            >
              <b>
                #{j.id}
                {j.mandatory && <sup title="Mandatory">*</sup>}
              </b>
              <span>{dollars(j.margin)}</span>
              <span>
                {j.open}–{j.due}
              </span>
              <span>{quote ? dollars(quote.fee) : '—'}</span>
              <span className={tone(action)}>{action ?? 'Pending'}</span>
            </button>
          ))}
          <small>* Mandatory · — No usable courier quote</small>
        </>
      )}
      {!s.arrivals.length &&
        s.vans.map((v) => (
          <button
            className="initial-row"
            key={v.driver}
            aria-pressed={v === selectedVan}
            onClick={() => selectVan(v.driver)}
          >
            Van {v.driver + 1} · {v.trips.flat().length} stops
            <ChevronRight />
          </button>
        ))}
    </section>
  )
}
function Facts({ s, selected, van }: PickProps) {
  const v = s.vans[van]
  const offer = s.arrivals.find((a) => a.job.id === selected)
  if (!offer)
    return (
      <section className="econ-facts">
        <h2>
          Van {van + 1} · {v.status}
        </h2>
        <p>
          {v.lock ? `Committed until ${timeText(v.lock.end)}.` : 'No locked leg.'} {v.cargo.length}{' '}
          parcels onboard.
        </p>
        {v.trips.map(
          (trip, i) =>
            trip.length > 0 && (
              <p key={i}>
                {i ? 'Reload ' + i : 'Onboard'} · {trip.map((n) => '#' + n).join(' → ')}
              </p>
            ),
        )}
        {v.cargo
          .filter((id) => !v.trips.flat().includes(id))
          .map((id) => (
            <p key={id}>#{id} · canceled freight, unload at depot</p>
          ))}
        <small>Only depot reloads can add cargo. Canceled parcels stay onboard until unload.</small>
      </section>
    )
  const { job: j, quote: q, action } = offer
  return (
    <section className="econ-facts">
      <div className="between">
        <h2>Order #{j.id}</h2>
        <b className={tone(action)}>{action ?? 'Pending'}</b>
      </div>
      <dl>
        <dt>If delivered</dt>
        <dd>{dollars(j.margin)}</dd>
        <dt>Service window</dt>
        <dd>
          {j.open}–{j.due} min
        </dd>
        <dt>Mandatory</dt>
        <dd>{j.mandatory ? 'Yes' : 'No'}</dd>
        <dt>Decline penalty</dt>
        <dd>{dollars(j.penalty!)}</dd>
      </dl>
      <div className="quote-details">
        <div className="between">
          <strong>
            {q ? 'Eligible courier quote' : j.quote ? 'Quote fails eligibility' : 'No courier quote'}
          </strong>
          {q && <b>{dollars(q.fee)}</b>}
        </div>
        {q && (
          <p>
            Pickup {timeText(q.pickup)} · Start {timeText(q.start)} · Expires {timeText(q.valid_until)}
          </p>
        )}
        <small>
          {s.used === undefined
            ? `${s.slots} slots available`
            : `${s.used} of ${s.slots} courier slots booked`}{' '}
          · Valid for this batch only
        </small>
      </div>
      <small>Known at decision time. No reason was recorded.</small>
      {v && (
        <p>
          Van {v.driver + 1} · {v.status} · {v.cargo.length} parcels onboard
        </p>
      )}
    </section>
  )
}
function Waterfall({ totals: t }: { totals: Totals }) {
  const lines: [string, number][] = [
    ['Earned margins incl. initial', t.earned],
    ['Vehicle distance', -t.vehicle],
    ['Overtime', -t.labor],
    ['Courier invoices', -t.fee],
    ['Decline penalties', -t.penalty],
    ['Disruption charges', -t.disruption],
  ]
  let level = 0
  return (
    <section className="waterfall">
      <div className="between">
        <h2>Modeled contribution</h2>
        <span>Synthetic USD</span>
      </div>
      {lines.map(([name, cents]) => {
        const start = level
        level += cents
        const min = Math.min(0, t.net),
          span = t.earned - min
        return (
          <div className="bill-line" key={name}>
            <span>{name}</span>
            <div>
              <i
                style={{
                  left: `${(100 * (Math.min(start, level) - min)) / span}%`,
                  width: `${(100 * Math.abs(cents)) / span}%`,
                }}
              />
            </div>
            <b>{dollars(cents || 0)}</b>
          </div>
        )
      })}
      <div className="net between">
        <h2>Day net</h2>
        <strong>{dollars(t.net)}</strong>
      </div>
      <dl>
        <dt>Fulfilled / offered</dt>
        <dd>{ratio(t.completed, t.offered)}</dd>
        <dt>Low-margin fulfilled</dt>
        <dd>{ratio(t.low_completed, t.low)}</dd>
        <dt>Van / courier delivered</dt>
        <dd>
          {t.internal} / {t.external}
        </dd>
        <dt>Declined / canceled</dt>
        <dd>
          {t.rejected} / {t.canceled}
        </dd>
        <dt>Overtime · fleet</dt>
        <dd>{(t.paid_ms / 3600000).toFixed(2)} h</dd>
        <dt>Disrupted stops</dt>
        <dd>{t.changes}</dd>
        <dt>Initial deliveries</dt>
        <dd>{t.initial}</dd>
        <dt>Fleet distance</dt>
        <dd>{(t.mm / 1e6).toFixed(2)} km</dd>
      </dl>
      <small>
        Low margin ≤ $12.50. Cancellations stay in the denominator. Normal shift wages are sunk through
        minute 165.
      </small>
    </section>
  )
}
function Compare({
  pair,
  totals,
  view,
  inspect,
}: {
  pair: Pair
  totals: Totals
  view: Page
  inspect: (n: number) => void
}) {
  const { base, day } = pair,
    b = base.totals,
    a = totals,
    changes = differences(base, day)
  const delta = a.net - b.net
  const policy = day.settings.against !== 'recorded'
  const flipped = day.entries.filter((e) => e.done !== base.entries[e.id - 1].done)
  const [filter, setFilter] = useState<'assignments' | 'completion' | 'invoice'>('assignments')
  const rows =
    filter === 'assignments'
      ? changes
      : day.entries.flatMap((e) => {
          const old = base.entries[e.id - 1]
          const fact = (j: typeof e) =>
            filter === 'invoice'
              ? dollars(j.fee)
              : j.done
                ? 'Delivered'
                : j.cancel !== null
                  ? 'Canceled'
                  : 'Declined'
          return fact(e) === fact(old)
            ? []
            : [{ id: e.id, time: day.orders[e.id].release, from: fact(old), to: fact(e) }]
        })
  const costs = [
    ['Earned margins', b.earned, a.earned],
    ['Vehicle cost', b.vehicle, a.vehicle],
    ['Overtime', b.labor, a.labor],
    ['Decline penalties', b.penalty, a.penalty],
    ['Disruptions', b.disruption, a.disruption],
  ] as const
  const metrics = [
    ['Day net', dollars(b.net), dollars(a.net), signed(delta)],
    ['Deliveries', b.completed, a.completed, a.completed - b.completed],
    [
      'Low margin',
      ratio(b.low_completed, b.low),
      ratio(a.low_completed, a.low),
      a.low_completed - b.low_completed,
    ],
    ['Courier spend', dollars(b.fee), dollars(a.fee), signed(a.fee - b.fee)],
  ]
  return (
    <section className="econ-compare">
      <div className="between">
        <h2>
          {view === 'reprice'
            ? 'Same decisions'
            : policy
              ? 'Same prices · policy comparison'
              : 'Scenario difference'}
        </h2>
      </div>
      <div className="metric-line">
        <span />
        <b>{policy ? policies[day.settings.against as Policy] : 'Recorded'}</b>
        <b>{view === 'reprice' ? 'Repriced' : policies[day.settings.policy]}</b>
        <span>Change</span>
      </div>
      {metrics.map(([name, x, y, z]) => (
        <div className="metric-line" key={name}>
          <span>{name}</span>
          <span>{x}</span>
          <b>{y}</b>
          <span>
            {typeof z === 'number' && z > 0 ? '+' : ''}
            {z}
          </span>
        </div>
      ))}
      <details className="cost-deltas">
        <summary>Compare other day amounts</summary>
        {costs.map(([label, old, value]) => (
          <div className="metric-line" key={label}>
            <span>{label}</span>
            <span>{dollars(old)}</span>
            <b>{dollars(value)}</b>
            <span>{signed(value - old)}</span>
          </div>
        ))}
        <small>Charges are positive amounts. A negative change in a charge means less was paid.</small>
      </details>
      {delta > 0 && a.completed < b.completed && (
        <p className="tradeoff" role="status">
          Higher contribution, fewer deliveries.
        </p>
      )}
      {view === 'rerun' && (
        <>
          <p>
            {policy
              ? 'Both policies started from the same initial fleet and adjusted prices.'
              : 'Compared with the original recording. Different prices or policies are not evidence of policy lift.'}
          </p>
          <h2>What changed?</h2>
          <div className="breakdown">
            {(['assignments', 'completion', 'invoice'] as const).map((k, i) => (
              <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}>
                {[`${changes.length} assignments`, `${flipped.length} outcomes`, 'Courier bills'][i]}
              </button>
            ))}
          </div>
          <small>
            {filter === 'assignments'
              ? `${changes.filter((c) => !c.from.startsWith('Van') || !c.to.startsWith('Van')).length} switched between van, courier or decline. Other assignment changes are van swaps.`
              : filter === 'completion'
                ? 'Completion changed for these orders.'
                : 'Actual courier invoices, including charges after handoff.'}
          </small>
          <div className="change-list" key={filter}>
            {!rows.length && <p>No changes in this category.</p>}
            {rows.map((c) => (
              <button key={c.id} onClick={() => inspect(c.id)}>
                <b>#{c.id}</b>
                <span>{c.from}</span>
                <ArrowRight />
                <span>{c.to}</span>
                <small>{timeText(c.time)}</small>
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  )
}
function Outcomes({ day, inspect }: { day: Day; inspect: (n: number) => void }) {
  return (
    <section className="outcomes">
      <h2>Realized outcomes · incoming orders</h2>
      <small>Shared vehicle and labor costs are billed to the fleet, not to individual orders.</small>
      <div className="outcome-list">
        {day.entries
          .filter((j) => j.action !== 'initial')
          .map((j) => (
            <button key={j.id} onClick={() => inspect(j.id)}>
              <b>#{j.id}</b>
              <span>{j.driver !== null ? `Van ${j.driver + 1}` : verdict(day, j.id)}</span>
              <span>
                {j.cancel !== null
                  ? `Canceled ${timeText(j.cancel)}`
                  : j.done
                    ? `Done ${timeText(j.end!)}`
                    : 'Declined'}
              </span>
              <span>
                {j.fee ? `Invoice ${dollars(j.fee)}` : j.penalty ? `Penalty ${dollars(j.penalty)}` : '—'}
              </span>
            </button>
          ))}
      </div>
    </section>
  )
}
function Editor({
  page,
  settings,
  edit,
  choose,
  apply,
  busy,
  cancel,
  error,
  latency,
  repriced,
}: {
  repriced?: number
  page: Page
  settings: Inputs
  edit: (s: Inputs) => void
  choose: (p: Page) => void
  apply: () => void
  busy: boolean
  cancel: () => void
  error: string
  latency: number
}) {
  const run = page === 'rerun'
  const fields = [...(run ? ['percent' as const] : []), 'km', 'hour', 'churn'] as const
  const titles = {
    percent: 'Courier quotes',
    km: 'Vehicle · per km',
    hour: 'Overtime · per hour',
    churn: 'Per disrupted stop',
  }
  return (
    <section className="econ-controls">
      <h2>Change assumptions</h2>
      <div className="tabs-econ">
        {categories.slice(1).map((key) => (
          <button key={key} aria-pressed={page === key} onClick={() => choose(key)}>
            {names[key]}
          </button>
        ))}
      </div>
      <p>
        {run
          ? 'Prices go into each native decision. Events and fleet stay fixed.'
          : 'Same decisions · Recalculate the recorded day without changing any assignments.'}
      </p>
      {repriced !== undefined && (
        <output className="instant-total" aria-live="polite">
          Day net · {dollars(repriced)} ({signed(repriced - recorded.totals.net)})
        </output>
      )}
      {run && (
        <div className="quote-shortcuts">
          {[50, 100, 200].map((percent) => (
            <button
              key={percent}
              aria-pressed={settings.percent === percent}
              onClick={() => edit({ ...settings, percent })}
            >
              {percent === 50 ? 'Half price' : percent === 100 ? 'Original quotes' : 'Double fees'}
            </button>
          ))}
        </div>
      )}
      {fields.map((k) => (
        <label className="price" key={k}>
          <span>{titles[k]}</span>
          <output>{k === 'percent' ? `${settings[k]}%` : dollars(settings[k])}</output>
          <input
            type="range"
            data-setting={k}
            aria-label={titles[k]}
            aria-valuetext={k === 'percent' ? `${settings[k]} percent` : dollars(settings[k])}
            min={bounds[k][0]}
            max={bounds[k][1]}
            step={k === 'percent' ? 5 : k === 'hour' ? 100 : k === 'churn' ? 25 : 5}
            value={settings[k]}
            onChange={(e) => edit({ ...settings, [k]: +e.target.value })}
          />
        </label>
      ))}
      {run ? (
        <>
          <div className="policies">
            {(['policy', 'against'] as const).map((k) => (
              <label key={k}>
                {k === 'policy' ? 'Run policy' : 'Compare with'}
                <select value={settings[k]} onChange={(e) => edit({ ...settings, [k]: e.target.value })}>
                  {k === 'against' && <option value="recorded">Recording</option>}
                  {Object.entries(policies).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <button className="apply-run" disabled={!ready || busy} onClick={apply}>
            {busy ? 'Running dispatch…' : 'Apply · Re-run dispatch'} <ArrowRight />
          </button>
          {busy && <button onClick={cancel}>Cancel</button>}
          {!ready && (
            <p role="alert">
              Native engine unavailable. Install Python 3.10+ and Rust stable, then restart npm start.
              Recording and repricing still work.
            </p>
          )}
          {!!latency && <small>End to end · {latency.toFixed(1)} ms, including verification</small>}
        </>
      ) : (
        <button className="zero" onClick={() => edit({ ...settings, hour: 0, churn: 0 })}>
          No overtime or disruption charges
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  )
}

export default function Economics(mode: ModeProps) {
  const [boot] = useState(() => load(mode.hash))
  const [page, setPage] = useState(boot.link.page),
    [settings, setSettings] = useState(boot.link.settings)
  const [pair, setPair] = useState<Pair>(original),
    [job] = useState(latest)
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(boot.error),
    [notice, notify] = useState('')
  const [time, seek] = useState(boot.link.time),
    [pending, hide] = useState(boot.link.pending)
  const [selected, pickId] = useState(0),
    [truck, chooseTruck] = useState<number>()
  const jumpTo = useRef<HTMLDivElement>(null)
  const result = page === 'rerun' && pair !== original
  const { day } = pair
  const s = snapshot(day, time, pending)
  const current =
    s.arrivals.find((a) => a.job.id === selected) ??
    s.arrivals.find((a) => a.action === 'Courier') ??
    s.arrivals.find((a) => a.job.mandatory) ??
    s.arrivals[0]
  const chosen = truck === undefined ? (current?.job.id ?? 0) : 0
  const van = truck ?? (chosen ? assignment(s.plan, chosen) : 0)
  const end = time === 300
  const totals =
    page === 'reprice' ? bill(recorded.entries, recorded.trucks, recorded.orders, settings) : day.totals
  const link: ScenarioLink = { page, settings, time, pending }
  const share = econHash(link)
  useEffect(() => {
    if (mode.mode === 'economics') history.replaceState(null, '', share)
  }, [mode.mode, share])
  useEffect(
    () => () => {
      job.cancel()
      setBusy(false)
    },
    [job],
  )
  useEffect(() => {
    if (!notice) return
    const t = setTimeout(() => notify(''), 3200)
    return () => clearTimeout(t)
  }, [notice])
  function cancel() {
    job.cancel()
    setBusy(false)
  }
  const panels = useRef<HTMLDivElement>(null)
  function jump(t: number, id = 0, conceal = false) {
    if (busy) cancel()
    panels.current?.scrollTo(0, 0)
    seek(t)
    hide(conceal && t > 0 && t < 300)
    pickId(id)
    chooseTruck(undefined)
    notify('')
  }
  function clear() {
    cancel()
    setPair(original)
    setError('')
    setSettings(defaults)
  }
  function reset() {
    jumpTo.current?.parentElement?.scrollTo(0, 0)
    panels.current?.scrollTo(0, 0)
    window.scrollTo(0, 0)
    clear()
    setPage('recorded')
    jump(159)
  }
  function choose(next: Page) {
    if (next === page) return
    clear()
    setPage(next)
    if (next === 'reprice') {
      jump(300)
      window.scrollTo(0, 0)
    } else if (next === 'rerun' && !matchMedia('(max-width:820px)').matches)
      requestAnimationFrame(() =>
        jumpTo.current?.nextElementSibling?.scrollIntoView({ block: 'nearest' }),
      )
  }
  function edit(s: Inputs) {
    cancel()
    setError('')
    setPair(original)
    setSettings(s)
    if (page !== 'rerun') {
      setPage('reprice')
      jump(300)
    }
  }
  function inspect(id: number) {
    jump(day.orders[id].release, id)
    window.scrollTo(0, 0)
  }
  function pick(id: number) {
    pickId(id)
    chooseTruck(undefined)
    if (matchMedia('(max-width:820px)').matches) jumpTo.current?.scrollIntoView({ block: 'nearest' })
  }
  function apply() {
    setBusy(true)
    setError('')
    setPair(original)
    const start = performance.now()
    job.run(
      async (signal) => {
        const response = await fetch('/solve/economics', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(settings),
          signal,
        })
        if (!response.ok) throw Error(await response.text())
        const pair = readRuns(await response.json(), settings)
        return { ...pair, latency: performance.now() - start }
      },
      (pair) => {
        setPair(pair)
        setBusy(false)
        jump(300)
        window.scrollTo(0, 0)
      },
      (e) => {
        setError(e.message)
        setBusy(false)
      },
    )
  }
  if (mode.mode !== 'economics') return null
  const props = {
    s,
    selected: chosen,
    pick,
    van,
    selectVan: (id: number) => {
      chooseTruck(id)
      if (matchMedia('(max-width:820px)').matches) jumpTo.current?.scrollIntoView({ block: 'nearest' })
    },
  }
  const i = times.indexOf(time)
  const title = result
    ? policies[day.settings.policy] + ' · Native run'
    : page === 'reprice'
      ? 'Same decisions'
      : 'Recorded day'
  return (
    <>
      <Header
        {...mode}
        reset={reset}
        copied={notice.includes('copied')}
        share={async () => notify(await copyScenario(share))}
      />
      <main className="economics">
        <div className="econ-bar">
          <div className="econ-title">
            <b>{end ? 'End of day' : time ? `Minute ${time}` : 'Start of day'}</b>
            <span>{title}</span>
          </div>
          <nav aria-label="Batch navigation">
            <button onClick={() => jump(0)}>
              <RotateCcw />
              Start
            </button>
            <button
              aria-label="Previous batch"
              disabled={i === 0}
              onClick={() => jump(times[i - 1], 0, true)}
            >
              <ChevronLeft />
            </button>
            <button aria-label="Next batch" disabled={end} onClick={() => jump(times[i + 1], 0, true)}>
              Next batch
              <ChevronRight />
            </button>
            <button className={end ? 'active' : ''} onClick={() => jump(300)}>
              Day summary
            </button>
          </nav>
        </div>
        {!!notice && (
          <div className="econ-toast" role="status">
            {notice}
            <button onClick={() => notify('')}>
              <X />
            </button>
          </div>
        )}
        <div className="econ-content" aria-busy={busy}>
          <div ref={panels} className="econ-primary">
            {busy && (
              <div className="econ-progress" role="status">
                Running nine batches per policy…
              </div>
            )}
            {page === 'rerun' && !result && !busy && (
              <p className="draft">
                Showing recorded decisions and quotes until you apply the new settings.
              </p>
            )}
            {end ? (
              <>
                {(result || page === 'reprice') && (
                  <Compare pair={pair} totals={totals} view={page} inspect={inspect} />
                )}
                <Waterfall totals={totals} />
                <Outcomes day={day} inspect={inspect} />
              </>
            ) : (
              <>
                <Schematic {...props} />
                <div className="batch-caption">
                  {pending ? (
                    <button className="apply-run" onClick={() => hide(false)}>
                      Reveal decision
                      <ArrowRight />
                    </button>
                  ) : time > 0 ? (
                    <>
                      <span className="van">
                        <Truck />
                        {s.arrivals.filter((j) => j.action?.startsWith('Van')).length} on vans
                      </span>
                      <span className="courier">{s.used} courier</span>
                      <span className="decline">
                        {s.arrivals.filter((j) => j.action === 'Declined').length} declined
                      </span>
                      <button
                        onClick={() => {
                          hide(true)
                          pickId(0)
                          chooseTruck(undefined)
                        }}
                      >
                        Before decision
                      </button>
                    </>
                  ) : (
                    <b>56 initial deliveries · 7 vans</b>
                  )}
                </div>
                <Orders {...props} />
              </>
            )}
          </div>
          <aside>
            <div ref={jumpTo}>{!end && <Facts {...props} />}</div>
            <Editor
              page={page}
              settings={settings}
              edit={edit}
              choose={choose}
              apply={apply}
              busy={busy}
              cancel={cancel}
              error={error}
              latency={pair.latency}
              repriced={end && page === 'reprice' ? totals.net : undefined}
            />
            {!end && (
              <button className="show-day" onClick={() => jump(300)}>
                View full-day contribution <ArrowRight />
              </button>
            )}
            {end && (
              <button className="show-day" onClick={() => jump(159)}>
                Inspect minute 159 <ArrowRight />
              </button>
            )}
          </aside>
        </div>
      </main>
    </>
  )
}
