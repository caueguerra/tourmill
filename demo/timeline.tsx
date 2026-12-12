import {
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
} from 'react'
import { ChevronDown, ChevronUp, GripVertical, Pause, Play, RotateCcw } from 'lucide-react'
import { tag } from './vehicles.ts'
import type { Duty, Schedule, Visit } from './schedule.ts'
import type { Window } from './windows.ts'

export const minute = (n: number) => n.toFixed(1)
export function clock(n: number) {
  const seconds = Math.round(n * 60)
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map((x) => String(x).padStart(2, '0'))
    .join(':')
}
export type RangeEditor = {
  range: Window
  preview: (range?: Window) => void
  commit: (range: Window) => void
  pause: () => void
}
type Part = 'ready' | 'due' | 'move'
function WindowBand({
  range,
  preview,
  commit,
  pause,
  open,
  close,
  start,
}: { open: number; close: number; start: number } & RangeEditor) {
  const rail = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; range: Window; part: Part; pointer: number } | null>(null)
  const span = close - open
  const at = (time: number) => `${(100 * (time - open)) / span}%`
  function shift({ ready, due }: Window, part: Part, delta: number) {
    const move = Math.max(open - ready, Math.min(close - due, delta))
    if (part === 'move') return { ready: ready + move, due: due + move }
    if (part === 'ready') return { ready: Math.max(open, Math.min(due, ready + delta)), due }
    return { ready, due: Math.min(close, Math.max(ready, due + delta)) }
  }
  function handlers(part: Part) {
    return {
      onPointerDown: (e: PointerEvent<HTMLButtonElement>) => {
        if (!e.isPrimary || e.button !== 0) return
        pause()
        e.currentTarget.setPointerCapture(e.pointerId)
        drag.current = { x: e.clientX, range, part, pointer: e.pointerId }
      },
      onPointerMove: (e: PointerEvent<HTMLButtonElement>) => {
        const g = drag.current
        if (g && g.pointer === e.pointerId)
          preview(
            shift(g.range, g.part, Math.round(((e.clientX - g.x) * span) / rail.current!.clientWidth)),
          )
      },
      onPointerUp: (e: PointerEvent<HTMLButtonElement>) => {
        const g = drag.current
        if (!g || g.pointer !== e.pointerId) return
        drag.current = null
        commit(
          shift(g.range, g.part, Math.round(((e.clientX - g.x) * span) / rail.current!.clientWidth)),
        )
      },
      onPointerCancel: () => {
        drag.current = null
        preview()
      },
      onKeyDown: (e: KeyboardEvent<HTMLButtonElement>) => {
        if (e.key === 'Escape') {
          drag.current = null
          preview()
          return
        }
        if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return
        e.preventDefault()
        pause()
        commit(shift(range, part, (e.shiftKey ? 10 : 1) * (e.key === 'ArrowLeft' ? -1 : 1)))
      },
    }
  }
  return (
    <div className="window-rail" ref={rail}>
      <button
        className="band"
        style={{ left: at(range.ready), width: at(open + range.due - range.ready) }}
        aria-label={`Move window ${range.ready} to ${range.due} minutes`}
        title="Drag to move · arrows adjust by 1 min · Shift by 10"
        {...handlers('move')}
      >
        <GripVertical />
      </button>
      <button
        className="grip left"
        style={{ left: at(range.ready) }}
        aria-label={`Earliest start ${range.ready} min`}
        {...handlers('ready')}
      />
      <button
        className="grip right"
        style={{ left: at(range.due) }}
        aria-label={`Latest start ${range.due} min`}
        {...handlers('due')}
      />
      <i
        className="start-mark"
        title={`Actual start ${minute(start)} min`}
        style={{ left: at(start) }}
      />
    </div>
  )
}

type Props = {
  plan: Schedule
  chosen?: number
  selected?: number
  pick: (id: number) => void
  select: (id?: number) => void
  highlight: (id?: number) => void
  highlightStop: (id?: number) => void
  editor?: RangeEditor
  actual?: Visit
  impact?: string
  pending: boolean
  time: number
  playing: boolean
  toggle: () => void
  seek: (t: number) => void
  speed: number
  setSpeed: (n: number) => void
}
export function Timeline(p: Props) {
  const [folded, fold] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  const { plan, chosen, time, selected } = p
  const { ready: open, due: close } = plan.input.points[0]
  const span = close - open
  const pct = (t: number) => `${(100 * t) / span}%`
  useLayoutEffect(() => {
    if (selected === undefined) return
    if (folded) fold(false)
  }, [chosen, selected, plan])
  useLayoutEffect(() => {
    const row = list.current?.querySelector<HTMLElement>('.current-duty')
    if (row && list.current) {
      const top = row.offsetTop - list.current.scrollTop
      if (top < 0 || top + row.offsetHeight > list.current.clientHeight)
        list.current.scrollTop = row.offsetTop
    }
  }, [chosen, selected, plan, folded])
  function segment(r: Duty, v: Visit, kind: string, a: number, b: number) {
    if (b <= a) return null
    const label = `${tag(r.id)} · ${kind} ${v.stop ? `· Stop ${v.stop}` : '· Return to depot'} · ${minute(a)}–${minute(b)} min`
    return (
      <button
        key={`${v.stop}-${kind}`}
        className={`segment ${kind} ${time >= a && time < b ? 'now' : ''} ${v.stop === chosen && kind === 'Service' ? 'picked' : ''}`}
        style={{ left: pct(a - open), width: pct(b - a) }}
        aria-label={label}
        title={label}
        onClick={() => (v.stop ? p.pick(v.stop) : p.select(r.id))}
        onMouseEnter={() => p.highlightStop(v.stop || undefined)}
        onMouseLeave={() => p.highlightStop()}
      />
    )
  }
  return (
    <section className={`timeline ${folded ? 'folded' : ''}`} aria-label="Schedule playback">
      <div className="time-tools">
        <button className="fold" aria-expanded={!folded} onClick={() => fold(!folded)}>
          {folded ? <ChevronUp /> : <ChevronDown />}Schedule
        </button>
        <div className="legend">
          <span>Travel</span>
          <span>Wait</span>
          <span>Service</span>
        </div>
        {folded && p.pending && <span className="muted">Previous plan</span>}
        <div className="play-tools">
          <button
            title="Restart"
            aria-label="Restart schedule"
            disabled={p.pending}
            onClick={() => p.seek(open)}
          >
            <RotateCcw />
          </button>
          <button
            className="dark"
            aria-label={p.playing ? 'Pause schedule' : 'Play schedule'}
            disabled={p.pending}
            onClick={p.toggle}
          >
            {p.playing ? <Pause /> : <Play />}
          </button>
          <output title="Elapsed since the depot opened" aria-live="off">
            {clock(time - open)}
          </output>
          <select
            value={p.speed}
            aria-label="Playback rate in simulated minutes per second"
            onChange={(e) => p.setSpeed(+e.target.value)}
          >
            {[1, 5, 15, 30].map((rate) => (
              <option key={rate} value={rate}>
                {rate} min/s
              </option>
            ))}
          </select>
        </div>
      </div>
      {!folded && (
        <>
          <div className="lane axis">
            <span>Minutes</span>
            <div>
              <input
                type="range"
                min={open}
                max={close}
                step={0.1}
                value={time}
                disabled={p.pending}
                aria-label="Schedule time"
                aria-valuetext={clock(time - open)}
                onChange={(e) => p.seek(+e.target.value)}
              />
              {Array.from({ length: 7 }, (_, i) => (
                <small key={i} style={{ left: `${(100 * i) / 6}%` }}>
                  {Math.round(open + (span * i) / 6)}
                </small>
              ))}
            </div>
          </div>
          {p.editor && p.actual && chosen && (
            <div className="lane appointment">
              <b>Stop {chosen}</b>
              <WindowBand key={chosen} {...p.editor} open={open} close={close} start={p.actual.start} />
            </div>
          )}
          <div className="duty-list" ref={list} inert={p.pending}>
            {plan.routes.map((r) => (
              <div
                key={r.id}
                className={`lane duty ${r.id === selected ? 'current-duty' : ''}`}
                style={{ '--route': r.color } as CSSProperties}
                onMouseEnter={() => p.highlight(r.id)}
                onMouseLeave={() => p.highlight()}
              >
                <button aria-pressed={r.id === selected} onClick={() => p.select(r.id)}>
                  <i />
                  {tag(r.id)}
                </button>
                <div className="track">
                  {r.visits.flatMap((v) => [
                    segment(r, v, 'Travel', v.leave, v.arrival),
                    segment(r, v, 'Wait', v.arrival, v.start),
                    segment(r, v, 'Service', v.start, v.depart),
                  ])}
                  <i className="playhead" style={{ left: pct(time - open) }} />
                </div>
              </div>
            ))}
          </div>
          <div className="schedule-hint" aria-live="polite">
            {p.impact ||
              (p.editor
                ? `Allowed start ${p.editor.range.ready}–${p.editor.range.due} min · Drag the band or its edges · ◆ Actual start`
                : 'Select a delivery to edit its window')}
          </div>
        </>
      )}
    </section>
  )
}
