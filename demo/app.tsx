import { Activity, lazy, Suspense, useCallback, useEffect, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Check,
  ChevronDown,
  ChevronUp,
  FlaskConical,
  MousePointer2,
  Play,
  Square,
  X,
} from 'lucide-react'
import { Header, copyScenario, type ModeProps, type Mode } from './header.tsx'
import { DispatchWorkspace } from './dispatch.tsx'
import { TimedWorkspace } from './timed-workspace.tsx'
import './style.css'
import './windows.css'
import './dispatch.css'
import './economics.css'
import { decode, encode, generate, presets, type Scenario } from './scenario.ts'
import { latest, nativeSolve, type Solver } from './solver.ts'
import { snapshot, type Snapshot } from './vehicles.ts'
import { RouteMap } from './map.tsx'
import { Experiment, Fleet, Metrics, Settings } from './inspector.tsx'

function initial(hash: string) {
  try {
    return { input: hash ? decode(hash) : generate(), warning: '' }
  } catch {
    return { input: generate(), warning: 'Invalid scenario link. Showing the default instead.' }
  }
}
function Capacity({ solve, ...mode }: ModeProps & { solve: Solver }) {
  const [boot] = useState(() => initial(mode.hash))
  const [input, setInput] = useState(boot.input)
  const [past, setPast] = useState<Scenario[]>([]),
    [future, setFuture] = useState<Scenario[]>([])
  const [data, setData] = useState<Snapshot>()
  const [error, setError] = useState(''),
    [notice, setNotice] = useState(boot.warning)
  const [job] = useState(latest)
  const [before, setBefore] = useState(false),
    [playing, setPlaying] = useState(false)
  const [experiment, setExperiment] = useState(false),
    [collapsed, setCollapsed] = useState(false)
  const [selected, select] = useState<number>(),
    [hover, highlight] = useState<number>(),
    [stop, highlightStop] = useState<number>()
  const [editing, editStop] = useState<number>()
  const [fitKey, refit] = useState(0)
  const pending = data?.input !== input
  const stopReplay = useCallback(() => setPlaying(false), [])
  const routes = data?.[before ? 'before' : 'after'] ?? []
  function clear() {
    job.cancel()
    setError('')
    setNotice('')
    setPlaying(false)
    setBefore(false)
    setExperiment(false)
    select(undefined)
    highlight(undefined)
    highlightStop(undefined)
    editStop(undefined)
  }
  function replace(next: Scenario, fit = true) {
    clear()
    setInput(next)
    if (fit) refit((k) => k + 1)
    if (location.hash) history.replaceState(null, '', location.pathname)
  }
  function change(next: Scenario, fit = false) {
    setPast((prev) => [...prev.slice(-49), input])
    setFuture([])
    replace(next, fit)
  }
  function reset() {
    setPast([])
    setFuture([])
    replace(generate())
    setCollapsed(false)
  }
  function cancel() {
    if (!data) {
      reset()
      return
    }
    setPast([])
    setFuture([])
    replace(data.input)
  }
  const undo = past.length
    ? () => {
        setFuture([input, ...future])
        setPast(past.slice(0, -1))
        replace(past.at(-1)!)
      }
    : undefined
  const redo = future.length
    ? () => {
        setPast([...past, input])
        setFuture(future.slice(1))
        replace(future[0])
      }
    : undefined
  useLayoutEffect(() => {
    if (!pending || error) return
    const requested = performance.now()
    const timer = setTimeout(
      () => {
        job.run(
          (signal) => solve(input, signal),
          (result) => {
            result.latency = performance.now() - requested
            setData((prev) => snapshot(input, result, prev))
          },
          (e) => setError(`${e.message} Check that npm start is running.`),
        )
      },
      data && input.points === data.input.points ? 55 : 0,
    )
    return () => {
      clearTimeout(timer)
      job.cancel()
    }
  }, [input, job, solve, pending, error])
  useEffect(() => {
    const release = () => setBefore(false)
    const down = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setBefore(false)
        setPlaying(false)
        setExperiment(false)
        editStop(undefined)
        select(undefined)
        return
      }
      if (
        e.target instanceof HTMLElement &&
        e.target.closest('input,button,select,textarea,[contenteditable]')
      )
        return
      if (e.code === 'Space' && !pending) {
        e.preventDefault()
        if (!e.repeat) {
          setBefore(true)
          setPlaying(false)
        }
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault()
        ;(e.shiftKey ? redo : undo)?.()
      }
    }
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space') release()
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', release)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', release)
    }
  })
  useEffect(
    () => () => {
      setPlaying(false)
      setBefore(false)
      setExperiment(false)
    },
    [],
  )
  useEffect(() => {
    if (!notice) return
    const id = setTimeout(() => setNotice(''), 4000)
    return () => clearTimeout(id)
  }, [notice])
  async function share() {
    setNotice(await copyScenario(encode(input)))
  }
  const links = {
    selected,
    hover,
    stop,
    routes,
    select: (id?: number) => {
      select(id)
      editStop(undefined)
      highlightStop(undefined)
      setPlaying(false)
    },
    highlight,
    highlightStop,
  }
  if (mode.mode !== 'capacity') return null
  return (
    <>
      <Header
        {...mode}
        preset={input.preset}
        names={presets}
        choose={(i) => change(generate(i, input.seed, input.points.length - 1, input.budget), true)}
        reset={reset}
        share={share}
        copied={notice.includes('copied')}
      />
      <main className={collapsed ? 'collapsed' : ''}>
        <RouteMap
          {...links}
          points={data?.input.points ?? input.points}
          capacity={input.capacity}
          fitKey={fitKey}
          playing={playing}
          stopReplay={stopReplay}
          disabled={pending}
          undo={undo}
          redo={redo}
          editing={editing}
          setEditing={editStop}
          fitPoints={input.points}
          edit={(points) => change({ ...input, points })}
        >
          <div className="compare">
            <div className="floating">
              <button
                disabled={pending}
                aria-pressed={before}
                title="Hold to view the initial plan"
                onPointerDown={(e) => {
                  if (e.button === 0) {
                    e.currentTarget.setPointerCapture(e.pointerId)
                    setBefore(true)
                    stopReplay()
                  }
                }}
                onLostPointerCapture={() => setBefore(false)}
                onPointerUp={() => setBefore(false)}
                onPointerCancel={() => setBefore(false)}
                onKeyDown={(e) => {
                  if ([' ', 'Enter'].includes(e.key)) {
                    setBefore(true)
                    stopReplay()
                  }
                }}
                onKeyUp={() => setBefore(false)}
                onBlur={() => setBefore(false)}
              >
                Before
              </button>
              <button disabled={pending} aria-pressed={!before} onClick={() => setBefore(false)}>
                <Check />
                After
              </button>
            </div>
            <span>
              Hold <kbd>Space</kbd> to compare
            </span>
            <small>Euclidean simulation</small>
          </div>
          <button className="replay floating" disabled={pending} onClick={() => setPlaying(!playing)}>
            {playing ? (
              <>
                <Square />
                Stop playback
              </>
            ) : (
              <>
                <Play />
                Replay
              </>
            )}
          </button>
          <div className="caption">
            <span>Euclidean simulation</span>
            <span>
              <MousePointer2 />
              Drag a stop to re-solve
            </span>
          </div>
          {(notice || pending) && (
            <div role="status" className="toast floating">
              {pending ? (
                <>
                  {error || (data ? 'Updating · previous plan' : 'Solving with Native Rust…')}
                  {error && <button onClick={() => setError('')}>Retry</button>}
                  <button onClick={cancel}>{data ? 'Cancel' : 'Reset'}</button>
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
        <aside>
          <button
            className="collapse"
            aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)}
          >
            Route inspector {collapsed ? <ChevronUp /> : <ChevronDown />}
          </button>
          <div className="inspector">
            <Metrics data={data} before={before} pending={pending} />
            <Settings input={input} change={change} />
            {experiment ? (
              <Experiment
                input={input}
                solve={solve}
                close={() => setExperiment(false)}
                inspect={(t) => {
                  change(t.input)
                  setData(snapshot(t.input, t.result, data))
                }}
              />
            ) : (
              <>
                <div className="fleet-wrap" inert={pending}>
                  <Fleet
                    {...links}
                    data={data}
                    capacity={data?.input.capacity ?? input.capacity}
                    editStop={(id) => {
                      editStop(id)
                      document.querySelector('.map')?.scrollIntoView({ block: 'nearest' })
                    }}
                  />
                </div>
                <div className="experiment-button">
                  <button disabled={pending} onClick={() => setExperiment(true)}>
                    <FlaskConical />
                    Time vs. distance
                  </button>
                </div>
              </>
            )}
          </div>
        </aside>
      </main>
    </>
  )
}
const Economics = lazy(() => import('./econ-workspace.tsx'))
function hashMode(): Mode {
  if (location.hash.startsWith('#econ')) return 'economics'
  if (location.hash.startsWith('#dispatch')) return 'dispatch'
  return location.hash.startsWith('#tw2.') ? 'windows' : 'capacity'
}
function App() {
  const [mode, setMode] = useState(hashMode)
  const [visitedEconomics, visited] = useState(false)
  useEffect(() => {
    if (mode === 'economics') visited(true)
  }, [mode])
  const [revision, reload] = useState({ capacity: 0, windows: 0, dispatch: 0, economics: 0 })
  const [links, setLinks] = useState(() => ({
    capacity: '',
    windows: '',
    dispatch: '',
    economics: '',
    [mode]: location.hash,
  }))
  useEffect(() => {
    function restore() {
      const target = hashMode(),
        hash = location.hash
      setLinks((old) => ({ ...old, [target]: hash }))
      reload((old) => ({ ...old, [target]: old[target] + 1 }))
      setMode(target)
    }
    window.addEventListener('hashchange', restore)
    return () => window.removeEventListener('hashchange', restore)
  }, [])
  function switchMode(next: Mode) {
    if (next === mode) return
    history.replaceState(null, '', location.pathname)
    setMode(next)
  }
  const props = { mode, switchMode }
  return (
    <>
      <Activity mode={mode === 'capacity' ? 'visible' : 'hidden'}>
        <Capacity {...props} key={revision.capacity} hash={links.capacity} solve={nativeSolve} />
      </Activity>
      <Activity mode={mode === 'windows' ? 'visible' : 'hidden'}>
        <TimedWorkspace {...props} key={revision.windows} hash={links.windows} />
      </Activity>
      <Activity mode={mode === 'dispatch' ? 'visible' : 'hidden'}>
        <DispatchWorkspace {...props} key={revision.dispatch} hash={links.dispatch} />
      </Activity>
      <Activity mode={mode === 'economics' ? 'visible' : 'hidden'}>
        <Suspense fallback={<p role="status">Checking economic ledger…</p>}>
          {(visitedEconomics || mode === 'economics') && (
            <Economics {...props} key={revision.economics} hash={links.economics} />
          )}
        </Suspense>
      </Activity>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
