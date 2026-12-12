import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  ChevronDown,
  ChevronRight,
  CircleGauge,
  Clock3,
  Dices,
  FlaskConical,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react'
import { budgets, generate, type Scenario } from './scenario.ts'
import { latest, saving, type Result, type Solver } from './solver.ts'
import { fmt, tag, type Snapshot, type Vehicle } from './vehicles.ts'

function Field({
  name,
  value,
  min,
  max,
  commit,
  randomize,
}: {
  name: string
  value: number
  min: number
  max: number
  commit: (v: number) => void
  randomize?: () => void
}) {
  const [draft, setDraft] = useState(String(value))
  useEffect(() => setDraft(String(value)), [value])
  return (
    <label className="field">
      {name}
      <span>
        <input
          type="number"
          aria-label={name}
          min={min}
          max={max}
          required
          value={draft}
          inputMode="numeric"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              if (e.currentTarget.reportValidity()) e.currentTarget.blur()
            }
            if (e.key === 'Escape') {
              e.currentTarget.value = String(value)
              setDraft(String(value))
              e.currentTarget.blur()
            }
          }}
          onBlur={(e) => {
            if (!e.target.validity.valid) {
              setDraft(String(value))
              return
            }
            if (+e.target.value !== value) commit(+e.target.value)
          }}
        />
        {randomize && (
          <button aria-label="Randomize seed" title="Randomize seed" onClick={randomize}>
            <Dices />
          </button>
        )}
      </span>
    </label>
  )
}

export function Settings({
  input,
  change,
}: {
  input: Scenario
  change: (s: Scenario, fit?: boolean) => void
}) {
  const { budget, capacity, points, seed, preset } = input
  function regenerate(n: number) {
    change(generate(preset, n, points.length - 1, budget, capacity), true)
  }
  function resize(count: number) {
    const next = points.slice(0, count + 1)
    if (count >= points.length) {
      const more = generate(preset, seed, 400, budget, capacity).points
      const present = new Set(next.map((p) => `${p.x},${p.y}`))
      for (const q of more.slice(1)) {
        if (!present.has(`${q.x},${q.y}`)) next.push(q)
        if (next.length === count + 1) break
      }
    }
    change({ ...input, points: next }, true)
  }
  return (
    <section className="settings">
      <div className="between">
        <h2>Time budget</h2>
        <span className="muted">ms</span>
      </div>
      <div className="budgets" role="group" aria-label="Time budget in milliseconds">
        {budgets.map((b) => (
          <button
            key={b}
            aria-pressed={b === budget}
            onClick={() => {
              if (b !== budget) change({ ...input, budget: b })
            }}
          >
            {fmt(b)}
          </button>
        ))}
      </div>
      <div className="fields">
        <Field
          name="Capacity"
          min={Math.max(...points.map((q) => q.demand))}
          max={999}
          value={capacity}
          commit={(capacity) => change({ ...input, capacity })}
        />
        <Field name="Deliveries" min={20} max={400} value={points.length - 1} commit={resize} />
        <Field
          name="Seed"
          min={0}
          max={999999999}
          value={seed}
          commit={regenerate}
          randomize={() => regenerate(Math.floor(Math.random() * 100000))}
        />
      </div>
    </section>
  )
}

export function Metrics({
  data,
  before,
  pending,
}: {
  data?: Snapshot
  before: boolean
  pending: boolean
}) {
  const a = data?.result.before.cost ?? 0,
    b = data?.result.after.cost ?? 0
  const delta = saving(a, b)
  return (
    <section className="metrics" aria-label={pending ? 'Previous solve' : 'Distance comparison'}>
      <div className="between">
        <h2>
          {pending
            ? data
              ? 'Previous result'
              : 'Solving…'
            : before
              ? 'Initial distance'
              : 'Optimized distance'}
        </h2>
        <span className="engine">
          <i />
          Native Rust
        </span>
      </div>
      <div className="total">
        <strong>{data ? fmt(before ? a : b) : '—'}</strong> units
        {data && (
          <span className={'saving ' + (a < b ? 'worse' : '')}>
            {a > b ? <TrendingDown /> : a < b ? <TrendingUp /> : null}
            {delta}
          </span>
        )}
      </div>
      {(['Before', 'After'] as const).map((key, i) => {
        const value = i ? b : a
        return (
          <div key={key} className="comparison">
            <span>{key}</span>
            <div>
              <i style={{ width: `${(value / Math.max(a, b, 1)) * 100}%` }} />
            </div>
            <b>{data ? fmt(value) : '—'}</b>
          </div>
        )
      })}
      <div className="times">
        <div>
          <Clock3 />
          Solve time <b>{data ? data.result.elapsed.toFixed(1) : '—'} ms</b>
        </div>
        <div title="Browser request to validated result">
          <CircleGauge />
          End to end <b>{data ? data.result.latency.toFixed(1) : '—'} ms</b>
        </div>
      </div>
    </section>
  )
}

type FleetProps = {
  data?: Snapshot
  timed?: { fleet: number; chosen?: number; start: (id: number) => string }
  capacity: number
  routes: Vehicle[]
  selected?: number
  hover?: number
  stop?: number
  select: (id?: number) => void
  highlight: (id?: number) => void
  highlightStop: (id?: number) => void
  editStop: (id: number) => void
}
export function Fleet(p: FleetProps) {
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const container = list.current
    if (!container || p.selected === undefined) return
    const item =
      container.querySelector('[aria-current=true]') ?? container.querySelector('.chosen>.columns')
    if (!item) return
    const row = item.getBoundingClientRect(),
      bounds = container.getBoundingClientRect()
    const inset = p.timed?.chosen ? 44 : 0
    if (row.top < bounds.top + inset || row.bottom > bounds.bottom)
      container.scrollTop += row.top - bounds.top - inset - 8
  }, [p.selected, p.timed?.chosen, p.routes])
  return (
    <section className="fleet">
      <div className="between">
        <h2>
          Vehicles <span>{p.routes.length}</span>
        </h2>
        {p.timed && (
          <span className="count">
            {p.timed.fleet - p.routes.length} idle · {p.timed.fleet} available
          </span>
        )}
        {p.data && (
          <span className="count">
            {p.data.before.length} <ArrowRight /> {p.data.after.length} routes
          </span>
        )}
      </div>
      <div className="columns">
        <span>Vehicle</span>
        <span>Stops</span>
        <span>Load</span>
        <span>Distance</span>
        <span />
      </div>
      <div className="scroll" ref={list}>
        {p.routes.map((r) => {
          const open = p.selected === r.id,
            Icon = open ? ChevronDown : ChevronRight
          return (
            <div
              key={r.id}
              className={`row ${open ? 'chosen' : ''} ${p.hover === r.id ? 'linked' : ''}`}
              onMouseEnter={() => p.highlight(r.id)}
              onMouseLeave={() => p.highlight()}
            >
              <button
                className="columns"
                aria-expanded={open}
                onClick={() => {
                  p.highlight()
                  p.select(open ? undefined : r.id)
                }}
              >
                <b>
                  <i style={{ background: r.color }} />
                  {tag(r.id)}
                </b>
                <span>{r.stops.length}</span>
                <span className="load">
                  {r.load}
                  <small> / {p.capacity}</small>
                  <i>
                    <i style={{ background: r.color, width: `${(100 * r.load) / p.capacity}%` }} />
                  </i>
                </span>
                <b>{p.timed ? r.distance.toFixed(1) : fmt(r.distance)}</b>
                <Icon />
              </button>
              {open && (
                <div className="stops">
                  {!p.timed && <button onClick={() => p.editStop(0)}>Depot</button>}
                  {r.stops.map((id, index) => (
                    <button
                      key={id}
                      aria-current={p.timed?.chosen === id || undefined}
                      className={p.stop === id || p.timed?.chosen === id ? 'linked' : ''}
                      onClick={() => p.editStop(id)}
                      onFocus={() => p.highlightStop(id)}
                      onBlur={() => p.highlightStop()}
                      onMouseEnter={() => p.highlightStop(id)}
                      onMouseLeave={() => p.highlightStop()}
                    >
                      <span>{index + 1}</span> Stop {id}
                      <small>
                        {p.timed ? p.timed.start(id) : `Demand ${p.data!.input.points[id].demand}`}
                      </small>
                    </button>
                  ))}
                  <span>Return to depot</span>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}

type Trial = { input: Scenario; result: Result }
export function Experiment({
  input,
  solve,
  inspect,
  close,
}: {
  input: Scenario
  solve: Solver
  inspect: (t: Trial) => void
  close: () => void
}) {
  const [trials, setTrials] = useState<Trial[]>([])
  const [message, setMessage] = useState('')
  const [job] = useState(latest)
  useEffect(() => {
    job.run(
      async (signal) => {
        for (const budget of budgets) {
          const scenario = { ...input, budget }
          const result = await solve(scenario, signal)
          if (signal.aborted) return
          setTrials((prev) => [...prev, { input: scenario, result }])
        }
      },
      () => setMessage('Complete'),
      (err) => setMessage(err.message),
    )
    return job.cancel
  }, [input, solve, job])
  const costs = trials.map((t) => t.result.after.cost)
  const low = Math.min(...costs) - 1,
    high = Math.max(...costs) + 1
  return (
    <section className="experiment">
      <div className="between">
        <h2>
          <FlaskConical />
          Time vs. distance
        </h2>
        <button onClick={close}>
          {message ? 'Close' : 'Cancel'}
          <X />
        </button>
      </div>
      <p>Independent runs · select a row to inspect its plan.</p>
      <svg viewBox="0 0 300 96" aria-label="Distance in units by measured solve time in ms">
        {[8, 44, 80].map((y) => (
          <path key={y} d={`M40 ${y}H295`} stroke="#ddd" />
        ))}
        {!!trials.length && (
          <>
            <text y="12">{fmt(high)}</text>
            <text y="83">{fmt(low)}</text>
            <text x="40" y="95">
              0 ms
            </text>
            <text x="249" y="95">
              {fmt(Math.round(Math.max(1000, ...trials.map((t) => t.result.elapsed))))} ms
            </text>
          </>
        )}
        {trials.map(({ input, result }) => (
          <circle
            key={input.budget}
            r="4"
            fill="#067c67"
            cx={40 + (255 * result.elapsed) / Math.max(1000, ...trials.map((t) => t.result.elapsed))}
            cy={8 + (72 * (high - result.after.cost)) / (high - low)}
          />
        ))}
      </svg>
      <div className="between">
        <span>Budget</span>
        <span>Measured</span>
        <span>Distance</span>
      </div>
      {trials.map((t) => (
        <button className="trial" key={t.input.budget} onClick={() => inspect(t)}>
          <span>{fmt(t.input.budget)} ms</span>
          <span>{t.result.elapsed.toFixed(1)} ms</span>
          <b>
            {fmt(t.result.after.cost)} <ChevronRight />
          </b>
        </button>
      ))}
      <p role="status">{message || `Running ${budgets[trials.length]} ms…`}</p>
    </section>
  )
}
