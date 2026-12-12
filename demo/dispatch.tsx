import { useEffect, useRef, useState, type CSSProperties } from 'react'
import {
  Check,
  ChevronDown,
  ChevronUp,
  ChevronLeft,
  ChevronRight,
  LockKeyhole,
  Pause,
  Play,
  RotateCcw,
  X,
} from 'lucide-react'
import fixture from '../replay/dispatch-v1.json'
import { readBremen } from './bremen.ts'
import { readRecording, type Recording } from './recording.ts'
import {
  dispatchHash,
  bremenOpening,
  opening,
  place,
  readCursor,
  reconcile,
  replay,
  type Cursor,
  type Feed,
  type Segment,
  type Snapshot,
} from './replay.ts'
import { Header, copyScenario, type ModeProps } from './header.tsx'
import {
  DispatchMap,
  color,
  label,
  owner,
  status,
  truckStatus,
  type Focus,
  type Linked,
} from './dispatch-map.tsx'
import { clock } from './timeline.tsx'

function load() {
  try {
    const day = readRecording(fixture)
    reconcile(day)
    return { day }
  } catch (e) {
    return { error: (e as Error).message }
  }
}
const recording = load()
let bremen: Promise<Recording> | undefined
function loadBremen() {
  return (bremen ??= import('../report/wave6/development-replay.json').then(({ default: data }) => {
    const day = readBremen(data)
    reconcile(day)
    return day
  }))
}
const mins = (n: number) => Number(n.toFixed(2)) + ' min'
function turn(day: Recording, s: Snapshot, direction: number) {
  const frames = day.frames
  const frame =
    direction > 0 ? frames.find((f) => f.time > s.time) : frames.findLast((f) => f.time < s.time)
  return frame
    ? { time: frame.time, view: 'pending' as const }
    : { time: direction > 0 ? s.close : 0, view: 'revised' as const }
}
type Controls = Linked & {
  day: Recording
  jump: (cursor: Cursor, focus?: Focus) => void
  playing: boolean
  toggle: () => void
  rate: number
  setRate: (rate: number) => void
}
function FleetTimeline({ day, state: s, focus, pick, jump, playing, toggle, rate, setRate }: Controls) {
  const [folded, fold] = useState(false)
  const selected = focus.truck ?? (focus.order ? owner(s, focus.order) : undefined)
  const rows = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (selected === undefined || !rows.current) return
    const item = rows.current.querySelector<HTMLElement>('[aria-pressed=true]')
    if (!item) return
    const row = item.getBoundingClientRect(),
      box = rows.current.getBoundingClientRect()
    if (row.top < box.top || row.bottom > box.bottom) rows.current.scrollTop += row.top - box.top
  }, [selected, folded])
  const percent = (n: number) => `${(100 * n) / s.close}%`
  function segment(a: Segment, layer: string, index: number) {
    const title = `${layer} · ${a.kind} ${a.kind === 'travel' ? `to ${label(a.id)}` : a.id ? label(a.id) : 'at depot'} · ${mins(a.start)} – ${mins(a.end)}`
    return (
      <i
        key={layer + index}
        role="img"
        title={title}
        aria-label={title}
        className={`${a.kind} ${layer} ${a.id === focus.order ? 'target' : ''}`}
        style={{ left: percent(a.start), width: percent(a.end - a.start) }}
      />
    )
  }
  return (
    <section className="dispatch-timeline" aria-label="Fleet timeline">
      <div className="replay-controls">
        <button className="fold" aria-expanded={!folded} onClick={() => fold(!folded)}>
          {folded ? <ChevronUp /> : <ChevronDown />}Fleet
        </button>
        <button
          aria-label="Restart replay"
          title="Restart replay"
          onClick={() => jump({ time: 0, view: 'revised' })}
        >
          <RotateCcw />
        </button>
        <button
          aria-label="Previous event"
          title="Previous event"
          disabled={s.time === 0}
          onClick={() => jump(turn(day, s, -1))}
        >
          <ChevronLeft />
        </button>
        <button className="dark" aria-label={playing ? 'Pause' : 'Play'} onClick={toggle}>
          {playing ? <Pause /> : <Play />}
        </button>
        <button className="next-event" disabled={s.finished} onClick={() => jump(turn(day, s, 1))}>
          Next event
          <ChevronRight />
        </button>
        <output aria-live="off">{clock(s.time)}</output>
        <select
          aria-label="Simulated minutes per second"
          value={rate}
          onChange={(e) => setRate(+e.target.value)}
        >
          {[1, 5, 10, 20, 40].map((n) => (
            <option value={n} key={n}>
              {n} min/s
            </option>
          ))}
        </select>
        <div className="replay-legend">
          <span>Travel</span>
          <span>Wait</span>
          <span>Service</span>
          <span>Reload</span>
        </div>
      </div>
      <div className="d-lane replay-axis">
        <small>Minutes</small>
        <div>
          <input
            type="range"
            aria-label="Day clock"
            aria-valuetext={mins(s.time)}
            min="0"
            step="0.1"
            max={s.close}
            value={s.time}
            onChange={(e) =>
              jump(
                { time: +e.target.value, view: 'revised' },
                s.road && focus.truck !== undefined ? { truck: focus.truck } : {},
              )
            }
          />
          {(s.road
            ? [0, 50, 100, 150, 200, 250, s.close]
            : [0, 60, 120, 180, 240, 300, 360, s.close]
          ).map((n) => (
            <span key={n} style={{ left: percent(n) }}>
              {n}
            </span>
          ))}
        </div>
      </div>
      {s.road && s.trucks.some((t) => t.incomplete) && (
        <div className="missing-legs">
          Some street forecasts aren’t recorded. Select a truck for its stop order.
        </div>
      )}
      {!folded && (
        <div className="d-rows" ref={rows}>
          {s.trucks.map((t) => {
            const l = t.lock
            return (
              <button
                key={t.id}
                data-truck={t.id}
                className={`d-lane ${t.changed && s.exact ? 'changed' : ''}`}
                style={{ '--truck': color(t.id) } as CSSProperties}
                aria-pressed={selected === t.id}
                onClick={() => pick(selected === t.id ? {} : { truck: t.id })}
                title={`T${t.id} · ${truckStatus(t)} · ${t.load} units onboard`}
              >
                <span>
                  <b />T{t.id}
                  {l && <LockKeyhole />}
                </span>
                <div>
                  {t.executed.map((a, i) => segment(a, 'executed', i))}
                  {l &&
                    segment(
                      {
                        start: s.time,
                        end: l.end,
                        kind: l.kind,
                        id: l.kind === 'travel' ? l.dest : l.id,
                      },
                      'locked',
                      0,
                    )}
                  {t.queued.map((a, i) => segment(a, 'forecast', i))}
                  <em style={{ left: percent(s.time) }} />
                </div>
              </button>
            )
          })}
        </div>
      )}
    </section>
  )
}
function Inspect({ state: s, focus, pick }: Linked) {
  const job = focus.order ? s.jobs.get(focus.order) : undefined
  const id = focus.truck ?? (job ? owner(s, job.id) : undefined)
  const t = id === undefined ? undefined : s.trucks[id]
  if (!job && !t) return null
  return (
    <div className="inspect-dispatch">
      <button aria-label="Clear selection" onClick={() => pick({})}>
        <X />
      </button>
      {job && (
        <>
          <b>
            #{job.id} · {status(s, job.id)} {t ? `· T${t.id}` : ''}
          </b>
          <p>
            {job.release ? 'Dynamic' : 'Initial'} · {job.demand} units · Start {job.open}–{job.due} min ·
            Service {job.service} min
          </p>
        </>
      )}
      {t && !job && (
        <>
          <b>
            T{t.id} · {truckStatus(t)} {t.lock && `until ${mins(t.lock.end)}`}
          </b>
          <p>
            {t.load} units onboard · {t.remaining.length} stops queued
          </p>
          {t.onboard.some((id) => s.canceled.has(id)) && (
            <p>Canceled freight stays onboard until unload.</p>
          )}
          {[t.remaining.filter((id) => t.onboard.includes(id)), ...t.manifests].map(
            (trip, i) =>
              trip.length > 0 && (
                <div key={i} className="manifest">
                  <small>{i === 0 ? 'Onboard' : `Reload ${i}`}</small>
                  {trip.map((n) => (
                    <button key={n} onClick={() => pick({ order: n })}>
                      #{n}
                    </button>
                  ))}
                </div>
              ),
          )}
        </>
      )}
    </div>
  )
}
function Batch({ state: s, pick, focus, jump }: Linked & Pick<Controls, 'jump'>) {
  const b = s.batch
  if (!b || s.finished) return null
  const result = b.outcome
  // Editorial focus only; read the changed assignment and stop order from
  // this frame, never from a later executed trip.
  const featured = 2
  const reloaded = result?.plan[featured]?.[1]
  const moved = reloaded?.find(
    (id) => result?.disrupted.includes(id) && place(b.previous, id)?.truck !== featured,
  )
  const oldTruck = moved !== undefined ? place(b.previous, moved)?.truck : undefined
  const committed = b.locks[featured]
  function order(id: number) {
    const verdict = b.outcome ? (b.outcome.accepted.includes(id) ? 'Accepted' : 'Rejected') : 'Incoming'
    const assigned = result && place(result.plan, id)?.truck
    const description = `Order ${id}, ${verdict}${assigned !== undefined ? ` by T${assigned}` : ''}, ${s.jobs.get(id)!.demand} units`
    return (
      <button
        key={id}
        data-order={id}
        title={description}
        aria-label={description}
        aria-pressed={focus.order === id}
        className={verdict}
        onClick={() => pick({ order: id })}
      >
        {verdict === 'Accepted' ? <Check /> : verdict === 'Rejected' ? <X /> : null}#{id}
      </button>
    )
  }
  return (
    <section className="batch">
      <div className="between">
        <h2>
          {b.incoming.length} {s.exact ? 'incoming orders' : 'orders in last batch'}
        </h2>
        <span>{mins(b.time)} batch</span>
      </div>
      {s.road &&
        b.time === bremenOpening.time &&
        s.exact &&
        committed?.kind === 'travel' &&
        committed.dest === 0 && (
          <div className="road-story">
            {result && moved !== undefined && oldTruck !== undefined ? (
              <>
                <strong>
                  Order #{moved} moves from T{oldTruck} to T{featured}.
                </strong>{' '}
                T{featured} finishes its drive to the depot, reloads for {s.reload} minutes, then takes{' '}
                {reloaded!.map(label).join(' → ')}.
              </>
            ) : (
              <>
                T{featured} is heading back to the depot. Can it take more deliveries without changing
                that drive?
              </>
            )}
            <button
              onClick={() => pick(focus.truck === featured ? {} : { truck: featured })}
              aria-pressed={focus.truck === featured}
            >
              {focus.truck === featured ? 'Fleet view' : `Follow T${featured}`} <ChevronRight />
            </button>
          </div>
        )}
      <div className="incoming">{b.incoming.map(order)}</div>
      {b.requested.map((id) => (
        <button className="cancellation" key={id} onClick={() => pick({ order: id })}>
          {b.canceled.includes(id)
            ? `#${id} canceled · removed before decision`
            : `#${id} cancellation requested · not applied`}
        </button>
      ))}
      {s.pending ? (
        <button
          className="reveal"
          onClick={() => jump({ time: b.time, view: 'revised' }, s.road ? focus : {})}
        >
          Reveal decision <ChevronRight />
        </button>
      ) : (
        result && (
          <>
            <div className="decision-count">
              <b>{result.accepted.length} accepted</b>
              <span>{result.rejected.length} rejected</span>
              <span title="Observed decision latency">Decision {result.latency.toFixed(3)} ms</span>
            </div>
            <div className="compare-plans" role="group" aria-label="Compare at the decision time">
              {(['previous', 'revised'] as const).map((view) => (
                <button
                  key={view}
                  aria-pressed={s.exact && s.view === view}
                  onClick={() => jump({ time: b.time, view }, focus)}
                >
                  {view === 'previous' ? 'Previous' : 'Revised'} plan
                </button>
              ))}
            </div>
            <div className="changed-trucks">
              Changed routes · {result.changed.map((id) => `T${id}`).join(', ') || 'none'}
            </div>
            <div className="delta-list">
              {result.disrupted.map((id) => {
                const a = place(b.previous, id)!,
                  z = place(result.plan, id)!
                const change =
                  a.truck !== z.truck
                    ? `T${a.truck} → T${z.truck}`
                    : a.next !== z.next
                      ? `T${a.truck} · next ${label(a.next)} → ${label(z.next)}`
                      : `T${a.truck} · after reload ${a.nextJob ? label(a.nextJob) : 'none'} → ${z.nextJob ? label(z.nextJob) : 'none'}`
                return (
                  <button key={id} onClick={() => pick({ order: id })}>
                    <b>#{id}</b> {change}
                  </button>
                )
              })}
              {!result.disrupted.length && <span>No existing stops disrupted.</span>}
            </div>
          </>
        )
      )}
      <div className="locked-list">
        <LockKeyhole />
        <span>{s.exact ? 'Locked' : `At ${mins(b.time)}`}</span>
        {b.locks.map(
          (l, id) =>
            l && (
              <button
                key={id}
                onClick={() => jump({ time: b.time, view: s.exact ? s.view : 'revised' }, { truck: id })}
                aria-pressed={focus.truck === id}
                title={`${l.kind === 'travel' ? `To ${label(l.dest)}` : `Serving #${l.id}`} until ${mins(l.end)}`}
              >
                T{id}
              </button>
            ),
        )}
      </div>
    </section>
  )
}
function Estimate({ state: s }: Pick<Linked, 'state'>) {
  const [vehicle, price] = useState('0.40'),
    [labor, wage] = useState('20')
  const km = s.stats.distance / 1000,
    hours = (s.stats.active_vehicles * s.close) / 60
  const valid = [vehicle, labor].every((v) => v !== '' && Number.isFinite(+v) && +v >= 0 && +v <= 10000)
  return (
    <details className="estimate">
      <summary>Hypothetical operating cost</summary>
      <p>
        One paid driver per active truck for the full simulated day, including idle time. Vehicle rate
        excludes labor.
      </p>
      <div className="fields">
        <label className="field">
          Vehicle · €/km
          <input
            type="number"
            min="0"
            max="10000"
            step="any"
            value={vehicle}
            onChange={(e) => price(e.target.value)}
          />
        </label>
        <label className="field">
          Driver · €/hour
          <input
            type="number"
            min="0"
            max="10000"
            step="any"
            value={labor}
            onChange={(e) => wage(e.target.value)}
          />
        </label>
      </div>
      <p>
        {s.stats.active_vehicles} trucks × {s.close} min ÷ 60 = {hours.toFixed(1)} paid hours
      </p>
      <output>
        {valid
          ? `${km.toFixed(3)} km × €${vehicle} + ${hours.toFixed(1)} h × €${labor} ≈ €${(km * +vehicle + hours * +labor).toFixed(2)}`
          : 'Use rates from 0 to 10,000.'}
      </output>
    </details>
  )
}
function Summary({ state: s }: { state: Snapshot }) {
  const v = s.stats
  return (
    <section className="day-counts">
      <h2>
        {s.finished ? 'End of day' : 'Day so far'}
        <span>{mins(s.time)}</span>
      </h2>
      <div>
        <span>Accepted / offered</span>
        <b>
          {v.accepted} / {v.requests_offered}
        </b>
      </div>
      <div>
        <span>Dynamic deliveries completed</span>
        <b>{v.completed}</b>
      </div>
      <div>
        <span>Canceled after acceptance</span>
        <b>{v.canceled_after_accept}</b>
      </div>
      <div>
        <span>Disrupted stops</span>
        <b>{v.disrupted_stops}</b>
      </div>
      {s.road && (
        <>
          <div>
            <span>Distance driven</span>
            <b>{(v.distance / 1000).toFixed(2)} km</b>
          </div>
          <div>
            <span>Driving · fleet total</span>
            <b>{(s.driveSeconds / 60).toFixed(1)} min</b>
          </div>
        </>
      )}
      {s.finished && (
        <>
          <div>
            <span>Rejected</span>
            <b>{v.rejected}</b>
          </div>
          <div>
            <span>Initial completed / canceled</span>
            <b>
              {v.initial_completed} / {v.initial_canceled}
            </b>
          </div>
          <div>
            <span>Active trucks</span>
            <b>{v.active_vehicles}</b>
          </div>
          {s.road ? (
            <div>
              <span>Customer waiting · fleet total</span>
              <b>{(s.waitSeconds / 60).toFixed(1)} min</b>
            </div>
          ) : (
            <div>
              <span>Distance driven</span>
              <b>{v.distance.toFixed(2)} units</b>
            </div>
          )}
          <p>All trucks returned to the depot.</p>
          {s.road && <Estimate state={s} />}
        </>
      )}
    </section>
  )
}
function EventLog({ state: s, jump }: Pick<Controls, 'state' | 'jump'>) {
  const log = useRef<HTMLDivElement>(null)
  const current = s.feed[0].time
  useEffect(() => {
    if (log.current) log.current.scrollTop = 0
  }, [current])
  const visit = (e: Feed) =>
    jump(
      { time: e.time, view: s.pending && s.time === e.time ? 'pending' : 'revised' },
      { truck: e.truck, order: e.order },
    )
  return (
    <section className="event-log">
      <h2>Event feed</h2>
      <div ref={log}>
        {s.feed.map((e) => (
          <button
            key={`${e.time}-${e.title}-${e.order}`}
            onClick={() => visit(e)}
            className={e.decision ? 'arrival-event' : ''}
          >
            <time>{mins(e.time)}</time>
            <span>
              <b>{e.title}</b>
              {e.detail}
            </span>
            <ChevronRight />
          </button>
        ))}
      </div>
    </section>
  )
}
function Playback({
  day,
  changeRecording,
  ...props
}: ModeProps & { day: Recording; changeRecording: (road: boolean) => void }) {
  const [cursor, setCursor] = useState(() => {
    try {
      return readCursor(day, props.hash)
    } catch {
      return day.roads ? bremenOpening : opening
    }
  })
  const [notice, notify] = useState(() => {
    try {
      readCursor(day, props.hash)
      return ''
    } catch (e) {
      return (e as Error).message
    }
  })
  const [playing, play] = useState(false),
    [rate, setRate] = useState(day.roads ? 5 : 10),
    [focus, pickFocus] = useState<Focus>({})
  const [drawer, expand] = useState(true)
  const rows = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (rows.current) rows.current.scrollTop = 0
  }, [focus, cursor.view])
  const [foldTab, tab] = useState<'event' | 'day' | 'log'>(
    cursor.time < day.frames[0].time || cursor.time === day.initial.spec.close ? 'day' : 'event',
  )
  const close = day.initial.spec.close
  const pause = () => play(false)
  useEffect(() => {
    if (!playing && props.mode === 'dispatch' && !notice)
      history.replaceState(null, '', dispatchHash(cursor, day))
  }, [cursor, playing, props.mode, notice])
  function jump(next: Cursor, selection: Focus = {}) {
    notify('')
    pause()
    setCursor(next)
    pickFocus(selection)
    expand(true)
    tab(next.time === close || next.time < day.frames[0].time ? 'day' : 'event')
  }
  function pick(selection: Focus) {
    pause()
    pickFocus(selection)
    expand(true)
    tab('event')
  }
  function toggle() {
    if (playing) {
      pause()
      return
    }
    if (!day.roads || focus.truck === undefined || cursor.time >= close) pickFocus({})
    setCursor((c) => ({ view: 'revised', time: c.time >= close ? 0 : c.time }))
    play(true)
  }
  const time = cursor.time
  useEffect(() => {
    if (!playing) return
    // Derive every tick from one monotonic origin, not a count of intervals.
    const start = performance.now(),
      origin = time
    const timer = setInterval(
      () => {
        const t = Math.min(close, origin + ((performance.now() - start) * rate) / 1000)
        setCursor({ time: t, view: 'revised' })
        if (t >= close) {
          play(false)
          tab('day')
        }
      },
      matchMedia('(prefers-reduced-motion: reduce)').matches ? 500 : 60,
    )
    return () => clearInterval(timer)
  }, [playing, rate, close])
  useEffect(() => () => play(false), [])
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => notify(''), 3300)
    return () => clearTimeout(timer)
  }, [notice])
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        pause()
        pickFocus({})
        return
      }
      if (
        e.code === 'Space' &&
        !(e.target as Element)?.closest('input,select,button,textarea,[contenteditable]')
      ) {
        e.preventDefault()
        if (!e.repeat) toggle()
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  if (props.mode !== 'dispatch') return null
  const state = replay(day, cursor)
  const activeTab = foldTab === 'event' && (!state.batch || state.finished) ? 'day' : foldTab
  const links = { state, focus, pick, jump }
  return (
    <>
      <Header
        {...props}
        names={['Bremen · street routes', 'Synthetic · straight lines']}
        preset={day.roads ? 0 : 1}
        choose={(i) => {
          pause()
          changeRecording(i === 0)
        }}
        reset={() => jump({ time: 0, view: 'revised' })}
        share={async () => {
          pause()
          notify(await copyScenario(dispatchHash(cursor, day)))
        }}
        copied={notice.includes('copied')}
      />
      <main className={day.roads ? 'dispatch bremen' : 'dispatch'}>
        <div className="workspace">
          <div className="dispatch-stage">
            <DispatchMap {...links} />
            <div className="stage-title">
              <small>Recorded simulation · {day.day}</small>
              <span>
                {state.finished
                  ? 'Day complete'
                  : state.pending
                    ? 'Decision pending'
                    : state.exact && state.view === 'previous'
                      ? 'Previous plan'
                      : state.exact
                        ? 'Revised plan'
                        : 'Executing plan'}
              </span>
              <b>{mins(time)}</b>
            </div>
            {!!notice && (
              <div className="toast floating" role="status">
                {notice}
              </div>
            )}
          </div>
          <FleetTimeline
            day={day}
            {...links}
            playing={playing}
            toggle={toggle}
            rate={rate}
            setRate={setRate}
          />
        </div>
        <aside className={`dispatch-inspector tab-${activeTab} ${drawer ? '' : 'closed'}`}>
          <div className="drawer-tabs">
            {(['event', 'day', 'log'] as const).map((name, i) => (
              <button
                key={name}
                disabled={name === 'event' && (!state.batch || state.finished)}
                aria-pressed={drawer && activeTab === name}
                onClick={() => {
                  tab(name)
                  expand(true)
                }}
              >
                {['Decision', 'Day so far', 'Event feed'][i]}
              </button>
            ))}
            <button aria-label="Toggle details" aria-expanded={drawer} onClick={() => expand(!drawer)}>
              {drawer ? <ChevronDown /> : <ChevronUp />}
            </button>
          </div>
          <div className="dispatch-info" ref={rows}>
            <Inspect {...links} />
            <Batch {...links} />
            <Summary state={state} />
            <EventLog {...links} />
          </div>
        </aside>
      </main>
    </>
  )
}
export function DispatchWorkspace(props: ModeProps) {
  const [road, changeRecording] = useState(!props.hash.startsWith('#dispatch.dev-03.'))
  const [streets, loaded] = useState<Recording>()
  const [error, fail] = useState('')
  useEffect(() => {
    if (!road || streets || props.mode !== 'dispatch') return
    let active = true
    loadBremen().then(
      (day) => {
        if (active) loaded(day)
      },
      (e) => {
        if (active) fail(e.message)
      },
    )
    return () => {
      active = false
    }
  }, [road, streets, props.mode])
  const day = road ? streets : recording.day
  if (!day)
    return props.mode === 'dispatch' ? (
      <section className="record-loading">
        <p role="status">{(road ? error : recording.error) || 'Loading Bremen street routes…'}</p>
        <button onClick={() => changeRecording(!road)}>Switch recording</button>
        <button onClick={() => props.switchMode('capacity')}>Return to Capacity</button>
      </section>
    ) : null
  const hash = road === !props.hash.startsWith('#dispatch.dev-03.') ? props.hash : ''
  return <Playback key={day.day} day={day} {...props} hash={hash} changeRecording={changeRecording} />
}
