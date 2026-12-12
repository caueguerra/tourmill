import { useEffect, useLayoutEffect, useState } from 'react'
import { ChevronDown, ChevronUp, Clock3, GripHorizontal, X } from 'lucide-react'
import { Header, copyScenario, type ModeProps } from './header.tsx'
import { RouteMap } from './map.tsx'
import { Fleet } from './inspector.tsx'
import { Timeline, minute, type RangeEditor } from './timeline.tsx'
import { accepted, position, step, trace, type History, type Solved } from './schedule.ts'
import { latest, solveTimed } from './solver.ts'
import { tag } from './vehicles.ts'
import {
  editWindow,
  readTimed,
  rounds,
  timedHash,
  timedPresets,
  type TimedInput,
  type Window,
} from './windows.ts'

function load(hash: string) {
  try {
    return { input: hash ? readTimed(hash) : rounds(), notice: '' }
  } catch {
    return { input: rounds(), notice: 'Invalid schedule link. Showing Morning rounds instead.' }
  }
}
function assignment(plan: Solved | undefined, id?: number) {
  const route = plan?.routes.find((r) => id && r.stops.includes(id))
  const visit = route?.visits.find((v) => v.stop === id)
  return route && visit ? { route, visit } : undefined
}
function Comparison({ plan, previous, pending }: { plan: Solved; previous?: Solved; pending: boolean }) {
  const metrics = (s: Solved) => [
    s.routes.length,
    minute(s.distance),
    minute(s.waiting),
    minute(s.returned),
  ]
  const oldOwners = new Map(previous?.routes.flatMap((r) => r.stops.map((id) => [id, r.id] as const)))
  const switched = previous
    ? plan.routes.flatMap((r) => r.stops.filter((id) => oldOwners.get(id) !== r.id))
    : []
  const values = metrics(plan),
    old = previous && metrics(previous)
  return (
    <section className="schedule-summary">
      <div className="between">
        <h2>
          {pending ? 'Previous plan · not current' : previous ? 'Fleet changes' : 'Fleet schedule'}
        </h2>
        <span className="engine">
          <i />
          Native Rust · 1 s
        </span>
      </div>
      <div className="changes">
        {previous && (
          <>
            <span />
            <span>Previous plan</span>
            <b>Updated plan</b>
          </>
        )}
        {['Dispatched', 'Distance · units', 'Waiting · min', 'Last return · min'].map((label, i) => (
          <div key={label}>
            <span>{label}</span>
            <span>{old?.[i]}</span>
            <b>{values[i]}</b>
          </div>
        ))}
      </div>
      {previous && (
        <div className="matched" title="Estimated from shared deliveries, not driver identities">
          {switched.length
            ? `Estimated reassignments: ${switched.length <= 5 ? 'Stops ' + switched.join(', ') : switched.length + ' stops'}`
            : 'No estimated reassignments'}
        </div>
      )}
      <div className="timings">
        <Clock3 />
        Solve {minute(plan.elapsed)} ms <span>HTTP {minute(plan.latency)} ms</span>
      </div>
    </section>
  )
}
function WindowFields({ editor, open, close }: { editor: RangeEditor; open: number; close: number }) {
  const [warning, warn] = useState('')
  return (
    <form
      className="window-fields"
      onFocus={editor.pause}
      onSubmit={(e) => {
        e.preventDefault()
        const form = new FormData(e.currentTarget),
          ready = Number(form.get('ready')),
          due = Number(form.get('due'))
        if (due < ready) {
          warn('Latest start must not precede earliest.')
          return
        }
        warn('')
        editor.commit({ ready, due })
      }}
    >
      <div className="fields">
        {(['ready', 'due'] as const).map((k) => (
          <label className="field" key={k}>
            {k === 'ready' ? 'Earliest' : 'Latest'}
            <input
              type="number"
              min={open}
              max={close}
              required
              name={k}
              defaultValue={editor.range[k]}
            />
          </label>
        ))}
        <button className="dark">Apply</button>
      </div>
      {warning && <span role="alert">{warning}</span>}
    </form>
  )
}

export function TimedWorkspace(mode: ModeProps) {
  const [boot] = useState(() => load(mode.hash))
  const [input, setInput] = useState(boot.input)
  const [historyState, save] = useState<History>({ past: [], future: [] })
  const { past, current, future } = historyState
  const [job] = useState(latest)
  const [notice, setNotice] = useState(boot.notice),
    [error, setError] = useState('')
  const [chosen, choose] = useState<number | undefined>(Math.min(2, input.points.length - 1))
  const [route, setRoute] = useState<number>(),
    [hover, setHover] = useState<number>(),
    [stop, setStop] = useState<number>()
  const highlight = (id?: number) => setHover(id),
    highlightStop = (id?: number) => setStop(id)
  const [draft, preview] = useState<Window>()
  const [collapsed, collapse] = useState(false)
  const [time, setTime] = useState(input.points[0].ready),
    [playing, play] = useState(false),
    [speed, setSpeed] = useState(15)
  const [fitKey, fit] = useState(0)
  const pending = current?.input !== input
  const previous = pending ? undefined : past.at(-1)
  const active = assignment(current, chosen),
    prior = assignment(previous, chosen)
  const selected = active?.route.id ?? route
  const shown = current?.input ?? input
  const { ready: open, due: close } = shown.points[0]
  const pause = () => play(false)
  const seek = (t: number) => {
    pause()
    setTime(t)
  }
  function clean() {
    job.cancel()
    pause()
    preview(undefined)
    highlight()
    highlightStop()
    setError('')
    setNotice('')
    if (location.hash) history.replaceState(null, '', location.pathname)
  }
  function pick(id: number) {
    if (pending) return
    if (matchMedia('(max-width:820px)').matches)
      requestAnimationFrame(() =>
        document.querySelector('.timed .timeline')?.scrollIntoView({ block: 'nearest' }),
      )
    choose(id)
    setRoute(undefined)
    preview(undefined)
    highlightStop()
    highlight()
    pause()
    collapse(false)
  }
  function select(id?: number) {
    if (pending) return
    if (id !== undefined && matchMedia('(max-width:820px)').matches)
      requestAnimationFrame(() =>
        document.querySelector('.timed .workspace')?.scrollIntoView({ block: 'nearest' }),
      )
    setRoute(id)
    choose(undefined)
    preview(undefined)
    highlightStop()
    highlight()
    pause()
  }
  function preset(index: number) {
    clean()
    save({ past: [], future: [] })
    setInput(rounds(index))
    choose(2)
    setRoute(undefined)
    fit((k) => k + 1)
    setTime(0)
    collapse(false)
  }
  function revert() {
    if (!current) {
      preset(0)
      return
    }
    clean()
    setInput(current.input)
  }
  function navigate(undo: boolean) {
    if (pending) {
      revert()
      return
    }
    const next = step(historyState, undo)
    if (!next.current || next === historyState) return
    clean()
    save(next)
    setInput(next.current.input)
    setTime(open)
  }
  const undo = current && (pending || past.length) ? () => navigate(true) : undefined
  const redo = !pending && future.length ? () => navigate(false) : undefined
  useLayoutEffect(() => {
    if (!pending || error) return
    const timer = setTimeout(
      () =>
        job.run(
          (signal) => solveTimed(input, signal, current),
          (result) => {
            save((h) => accepted(h, result))
            setTime(input.points[0].ready)
            highlight()
            highlightStop()
          },
          (e) =>
            setError(
              e.message === 'Failed to fetch'
                ? 'Cannot reach the local solver. Restart npm start.'
                : e.message,
            ),
        ),
      current ? 120 : 0,
    )
    return () => {
      clearTimeout(timer)
      job.cancel()
    }
  }, [job, input, pending, current, error])
  useEffect(() => {
    function handle(e: KeyboardEvent) {
      if (e.target instanceof HTMLElement && e.target.closest('input,select,textarea,[contenteditable]'))
        return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        ;(e.shiftKey ? redo : undo)?.()
      }
      if (e.key === 'Escape') {
        preview(undefined)
        pause()
      }
    }
    window.addEventListener('keydown', handle)
    return () => window.removeEventListener('keydown', handle)
  })
  useEffect(
    () => () => {
      play(false)
      preview(undefined)
    },
    [],
  )
  useEffect(() => {
    if (!notice) return
    const timeout = setTimeout(() => setNotice(''), 3500)
    return () => clearTimeout(timeout)
  }, [notice])
  useEffect(() => {
    if (!playing) return
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
    let last = performance.now()
    const timer = setInterval(
      () => {
        const now = performance.now(),
          delta = ((now - last) * speed) / 1000
        last = now
        setTime((t) => Math.min(close, t + delta))
      },
      reduce ? 500 : 40,
    )
    return () => clearInterval(timer)
  }, [playing, speed, close])
  useEffect(() => {
    if (time >= close) play(false)
  }, [time, close])

  if (mode.mode !== 'windows') return null
  const point = chosen ? input.points[chosen] : undefined
  const range = draft ?? point
  const editor: RangeEditor | undefined =
    chosen && range && active
      ? {
          range,
          pause,
          preview,
          commit: (range) => {
            preview(undefined)
            pause()
            if (point?.ready === range.ready && point.due === range.due) return
            clean()
            setInput(editWindow(input, chosen, range))
          },
        }
      : undefined
  let impact = ''
  if (draft && active && chosen) {
    const trial = trace(editWindow(input, chosen, draft), active.route.stops)
    const late = trial.visits.filter((v) => v.slack < -1e-9)
    impact = `Preview ${draft.ready}–${draft.due} min · ${late.length ? `${late.length} missed deadline${late.length > 1 ? 's' : ''} in previous order` : `Same order fits · return ${minute(trial.returned)} min`}`
  } else if (pending)
    impact = error
      ? 'Previous schedule only · adjust the window or revert'
      : 'Updating · previous schedule only'
  const routes = current?.routes ?? []
  const links = { selected, select, hover, highlight, highlightStop, stop, routes }
  const markers =
    current && time > open && !pending
      ? routes
          .filter((r) => time < r.returned)
          .map((r) => ({ ...position(shown, r, time), color: r.color, id: r.id }))
      : []
  return (
    <>
      <Header
        {...mode}
        preset={input.preset}
        names={timedPresets}
        choose={preset}
        reset={() => preset(0)}
        copied={notice.includes('copied')}
        share={async () => setNotice(await copyScenario(timedHash(input)))}
      />
      <main className={`timed ${collapsed ? 'collapsed' : ''}`}>
        <div className="workspace">
          <RouteMap
            {...links}
            points={shown.points}
            fitPoints={shown.points}
            capacity={shown.capacity}
            setEditing={() => {}}
            edit={() => {}}
            fitKey={fitKey}
            playing={false}
            stopReplay={pause}
            disabled={pending}
            undo={undo}
            redo={redo}
            appointment={{ pick, stop: chosen, markers }}
          >
            <div className="tw-caption floating">
              <Clock3 />
              {pending
                ? current
                  ? 'Previous plan'
                  : error
                    ? 'No schedule'
                    : 'Solving…'
                : `Depot · ${open}–${close} min`}
              <span>{shown.points.length - 1} deliveries</span>
            </div>
            <div className="caption">
              <span>Euclidean simulation</span>
              <span>1 unit = 1 min</span>
            </div>
            {(pending || notice) && (
              <div role="status" className="toast floating">
                {pending ? (
                  <>
                    {error || (current ? 'Updating · previous plan' : 'Solving with Native Rust…')}
                    {error && <button onClick={() => setError('')}>Retry</button>}
                    <button onClick={revert}>{current ? 'Revert' : 'Reset'}</button>
                  </>
                ) : (
                  <>
                    {notice}
                    <button aria-label="Dismiss" onClick={() => setNotice('')}>
                      <X />
                    </button>
                  </>
                )}
              </div>
            )}
          </RouteMap>
          {current && (
            <Timeline
              plan={current}
              chosen={chosen}
              selected={selected}
              pick={pick}
              select={select}
              highlight={highlight}
              highlightStop={highlightStop}
              editor={editor}
              actual={active?.visit}
              impact={impact}
              pending={pending}
              time={time}
              playing={playing}
              toggle={() => {
                if (time >= close) setTime(open)
                play(!playing)
              }}
              seek={seek}
              speed={speed}
              setSpeed={setSpeed}
            />
          )}
        </div>
        <aside>
          <button className="collapse" aria-expanded={!collapsed} onClick={() => collapse(!collapsed)}>
            {active && !pending
              ? `Stop ${chosen} · ${tag(active.route.id)} · ${minute(active.visit.start)} min`
              : 'Route inspector'}{' '}
            {collapsed ? <ChevronUp /> : <ChevronDown />}
          </button>
          <div className="inspector">
            <section className="appointment-info">
              {error && (
                <p className="schedule-error" role="alert">
                  {error}
                </p>
              )}
              {active && editor && chosen ? (
                <>
                  <div className="between">
                    <h2>
                      Stop {chosen}{' '}
                      <span style={{ color: active.route.color }}>{tag(active.route.id)}</span>
                    </h2>
                    <span className="muted">{pending ? 'Previous plan' : 'Service start · min'}</span>
                  </div>
                  <div className="total">
                    <strong>{minute(active.visit.start)}</strong> min{' '}
                    <span className="saving">{minute(Math.max(0, active.visit.slack))} min slack</span>
                  </div>
                  {prior && (
                    <p className="reassignment">
                      {tag(prior.route.id)} → {tag(active.route.id)} (estimated) · Start{' '}
                      {minute(prior.visit.start)} → {minute(active.visit.start)}
                    </p>
                  )}
                  <div className="visit-facts">
                    {[
                      ['Arrival', active.visit.arrival],
                      ['Wait', active.visit.wait],
                      ['Service', active.visit.depart - active.visit.start],
                      ['Depart', active.visit.depart],
                    ].map(([label, n]) => (
                      <span key={label}>
                        {label}
                        <b>{minute(+n)}</b>
                      </span>
                    ))}
                  </div>
                  <h2>
                    <GripHorizontal />
                    Allowed start · min
                  </h2>
                  <WindowFields
                    key={`${chosen}-${editor.range.ready}-${editor.range.due}`}
                    open={open}
                    close={close}
                    editor={editor}
                  />
                  <small>Service may finish after the latest start.</small>
                </>
              ) : (
                <>
                  <h2>{error ? 'Schedule unavailable' : pending ? 'Solving…' : 'Delivery windows'}</h2>
                  {!pending && (
                    <p>Choose a stop on the map or schedule to edit its allowed service start.</p>
                  )}
                </>
              )}
            </section>
            {current && <Comparison plan={current} previous={previous} pending={pending} />}
            <div className="fleet-wrap" inert={pending}>
              <Fleet
                {...links}
                timed={{
                  fleet: shown.fleet,
                  chosen,
                  start: (id) => `Start ${minute(assignment(current, id)!.visit.start)} min`,
                }}
                capacity={shown.capacity}
                editStop={pick}
              />
            </div>
          </div>
        </aside>
      </main>
    </>
  )
}
