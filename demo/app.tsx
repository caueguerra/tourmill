import { useCallback, useEffect, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  FlaskConical,
  Layers,
  MousePointer2,
  Play,
  RotateCcw,
  Share2,
  Square,
  X,
} from 'lucide-react'
import mark from './mark.svg?no-inline'
import './style.css'
import { decode, encode, generate, presets, type Scenario } from './scenario.ts'
import { latest, nativeSolve, type Solver } from './solver.ts'
import { snapshot, type Snapshot } from './vehicles.ts'
import { RouteMap } from './map.tsx'
import { Experiment, Fleet, Metrics, Settings } from './inspector.tsx'

function initial() {
  try {
    return { input: location.hash ? decode(location.hash) : generate(), warning: '' }
  } catch {
    return { input: generate(), warning: 'Invalid scenario link. Showing the default instead.' }
  }
}
const boot = initial()

function App({ solve }: { solve: Solver }) {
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
  useEffect(() => {
    function restore() {
      const { input, warning } = initial()
      replace(input)
      setPast([])
      setFuture([])
      setNotice(warning)
      history.replaceState(null, '', encode(input))
    }
    window.addEventListener('hashchange', restore)
    return () => window.removeEventListener('hashchange', restore)
  }, [])
  useEffect(() => {
    if (!notice) return
    const id = setTimeout(() => setNotice(''), 4000)
    return () => clearTimeout(id)
  }, [notice])
  async function share() {
    history.replaceState(null, '', encode(input))
    try {
      await navigator.clipboard.writeText(location.href)
      setNotice('Scenario link copied')
    } catch {
      setNotice('Copy the scenario link from the address bar.')
    }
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
  return (
    <>
      <header>
        <div className="brand">
          <img src={mark} width="34" height="34" alt="" />
          Tourmill<span>Routing playground</span>
        </div>
        <label className="preset">
          <Layers />
          <select
            aria-label="Scenario"
            value={input.preset}
            onChange={(e) =>
              change(generate(+e.target.value, input.seed, input.points.length - 1, input.budget), true)
            }
          >
            {presets.map((name, i) => (
              <option value={i} key={name}>
                {name}
              </option>
            ))}
          </select>
          <ChevronDown />
        </label>
        <div className="actions">
          <button onClick={reset}>
            <RotateCcw />
            Reset
          </button>
          <button className="dark" onClick={share}>
            {notice.includes('copied') ? <Copy /> : <Share2 />}Share
          </button>
        </div>
      </header>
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
createRoot(document.getElementById('root')!).render(<App solve={nativeSolve} />)
