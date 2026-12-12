import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { PointerEvent, ReactNode } from 'react'
import {
  CirclePlus,
  Hand,
  Maximize,
  Minus,
  MousePointer2,
  Plus,
  Redo2,
  Trash2,
  Undo2,
  X,
} from 'lucide-react'
import { limit, type Point } from './scenario.ts'
import { tag, type Vehicle } from './vehicles.ts'

type XY = { x: number; y: number }
type View = XY & { scale: number }
type Mode = 'select' | 'pan' | 'add'
type Gesture = { id: number; pointer: number; start: XY; view: View; moved: boolean; route?: number }
type Props = {
  appointment?: {
    stop?: number
    pick: (id: number) => void
    markers: (XY & { id: number; color: string })[]
  }
  editing?: number
  setEditing: (id?: number) => void
  fitPoints: Point[]
  points: Point[]
  capacity: number
  routes: Vehicle[]
  selected?: number
  hover?: number
  stop?: number
  playing: boolean
  disabled: boolean
  children: ReactNode
  fitKey: number
  select: (id?: number) => void
  highlight: (id?: number) => void
  highlightStop: (id?: number) => void
  edit: (points: Point[]) => void
  undo?: () => void
  redo?: () => void
  stopReplay: () => void
}
const clamp = (v: number) => Math.max(-limit, Math.min(limit, Math.round(v)))
const modes = [
  ['select', 'Select or move stops', MousePointer2],
  ['add', 'Add delivery', CirclePlus],
  ['pan', 'Pan map', Hand],
] as const

function Playback({ paths, done }: { paths: { d: string; color: string }[]; done: () => void }) {
  const layer = useRef<SVGGElement>(null)
  const started = useRef<number | null>(null)
  useLayoutEffect(() => {
    const group = layer.current!
    const paths = Array.from(group.querySelectorAll('path'), (path) => ({
      path,
      length: path.getTotalLength(),
    }))
    const longest = Math.max(1, ...paths.map((p) => p.length))
    const start = (started.current ??= performance.now())
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
    let frame: number
    function move(now: number) {
      const time = Math.min(1, (now - start) / 8500)
      const progress = reduce ? Math.floor(time * 24) / 24 : time
      for (const { path, length } of paths) {
        const { x, y } = path.getPointAtLength(Math.min(length, longest * progress))
        path.nextElementSibling!.setAttribute('transform', `translate(${x},${y})`)
      }
      if (time < 1) frame = requestAnimationFrame(move)
      else done()
    }
    move(performance.now())
    return () => cancelAnimationFrame(frame)
  }, [paths, done])
  return (
    <g ref={layer} pointerEvents="none">
      {paths.map(({ d, color }, i) => (
        <g key={i}>
          <path d={d} fill="none" />
          <g>
            <circle r="10" fill={color} stroke="white" strokeWidth="3" />
            <circle r="3" fill="white" />
          </g>
        </g>
      ))}
    </g>
  )
}

export function RouteMap(p: Props) {
  const { points, routes, selected, hover, stop, disabled, appointment } = p
  const grid = useId()
  const svg = useRef<SVGSVGElement>(null)
  const gesture = useRef<Gesture | null>(null)
  const [size, setSize] = useState({ w: 800, h: 600 })
  const [view, setView] = useState<View>({ x: 0, y: 0, scale: 1 })
  const [mode, setMode] = useState<Mode>('select')
  const [drag, setDrag] = useState<XY & { id: number }>()
  const { editing, setEditing } = p
  const { w, h } = size
  const small = w < 620
  const focus = routes.find((r) => r.id === selected)
  const toScreen = (q: XY) => ({ x: q.x * view.scale + view.x, y: q.y * view.scale + view.y })
  const fromScreen = (q: XY) => ({
    x: clamp((q.x - view.x) / view.scale),
    y: clamp((q.y - view.y) / view.scale),
  })
  function fit(ids?: number[]) {
    const list = ids ? [points[0], ...ids.map((id) => points[id])] : p.fitPoints
    const xs = list.map((a) => a.x),
      ys = list.map((a) => a.y)
    const x = Math.min(...xs),
      y = Math.min(...ys)
    const width = Math.max(...xs) - x,
      height = Math.max(...ys) - y
    const padX = matchMedia('(max-width:620px)').matches ? 24 : small ? 74 : 94,
      padY = appointment ? (small ? 64 : 59) : small ? 78 : 91
    const scale = Math.max(
      0.001,
      Math.min(12, (w - padX * 2) / Math.max(1, width), (h - padY * 2) / Math.max(1, height)),
    )
    setView({ scale, x: w / 2 - (x + width / 2) * scale, y: h / 2 - (y + height / 2) * scale })
  }
  function fitAll() {
    p.select()
    p.highlight()
    setEditing(undefined)
    fit()
  }
  function zoom(factor: number, x = w / 2, y = h / 2) {
    setView((v) => {
      const scale = Math.max(0.001, Math.min(30, v.scale * factor))
      return { scale, x: x - ((x - v.x) * scale) / v.scale, y: y - ((y - v.y) * scale) / v.scale }
    })
  }
  useLayoutEffect(() => {
    const el = svg.current!
    const observer = new ResizeObserver(([entry]) =>
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height }),
    )
    observer.observe(el)
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      zoom(Math.exp(-e.deltaY * 0.0015), e.clientX - rect.left, e.clientY - rect.top)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => {
      observer.disconnect()
      el.removeEventListener('wheel', wheel)
    }
  }, [])
  useLayoutEffect(() => {
    fit(appointment?.stop ? undefined : focus?.stops)
  }, [w, h, selected, p.fitKey, appointment?.stop])
  useEffect(() => {
    setMode('select')
    setDrag(undefined)
    gesture.current = null
  }, [p.fitKey])
  useEffect(() => {
    if (disabled) {
      setEditing(undefined)
      setDrag(undefined)
      gesture.current = null
    }
  }, [disabled])
  function local(e: PointerEvent) {
    const rect = svg.current!.getBoundingClientRect()
    return { x: e.clientX - rect.left, y: e.clientY - rect.top }
  }
  function hit(e: PointerEvent) {
    const el = (e.target as Element).closest<SVGElement>('[data-stop],[data-route]')
    return {
      id: Number(el?.dataset.stop ?? -1),
      route: el?.dataset.route === undefined ? undefined : +el.dataset.route,
    }
  }
  function down(e: PointerEvent<SVGSVGElement>) {
    if (!e.isPrimary || e.button !== 0 || disabled) return
    p.stopReplay()
    const { id, route } = hit(e)
    e.currentTarget.setPointerCapture(e.pointerId)
    gesture.current = {
      pointer: e.pointerId,
      id: mode === 'pan' ? -1 : id,
      route,
      start: local(e),
      view,
      moved: false,
    }
    p.highlight()
    p.highlightStop()
  }
  function move(e: PointerEvent<SVGSVGElement>) {
    const g = gesture.current
    if (!g) {
      if (e.pointerType !== 'mouse' || disabled || mode === 'pan') return
      const { id, route } = hit(e)
      p.highlight(route)
      p.highlightStop(id > 0 ? id : undefined)
      return
    }
    if (g.pointer !== e.pointerId) return
    const pos = local(e),
      dx = pos.x - g.start.x,
      dy = pos.y - g.start.y
    if (!g.moved && Math.hypot(dx, dy) < 3) return
    g.moved = true
    if (g.id < 0 || appointment) setView({ ...g.view, x: g.view.x + dx, y: g.view.y + dy })
    else setDrag({ id: g.id, ...fromScreen(pos) })
  }
  function add(pos: XY) {
    if (points.length <= 400) {
      p.edit([...points, { ...fromScreen(pos), demand: 1 }])
      if (points.length === 400) setMode('select')
    }
  }
  function update(id: number, change: Partial<Point>) {
    p.edit(points.map((q, i) => (i === id ? { ...q, ...change } : q)))
  }
  function up(e: PointerEvent<SVGSVGElement>) {
    const g = gesture.current
    if (!g || g.pointer !== e.pointerId) return
    gesture.current = null
    setDrag(undefined)
    const pos = local(e)
    if (Math.hypot(pos.x - g.start.x, pos.y - g.start.y) > 3) g.moved = true
    if (g.moved) {
      if (!appointment && g.id >= 0) update(g.id, fromScreen(pos))
      return
    }
    if (mode === 'pan') return
    if (appointment) {
      if (g.id > 0) appointment.pick(g.id)
      else p.select(g.route)
      return
    }
    if (g.id >= 0) setEditing(g.id)
    else if (mode === 'add') add(pos)
    else {
      setEditing(undefined)
      p.select(g.route)
    }
  }
  const screen = points.map((q, id) => toScreen(drag?.id === id ? drag : q))
  const pendingEdit =
    disabled &&
    points.length === p.fitPoints.length &&
    points.filter((q, i) => q !== p.fitPoints[i]).length === 1
  const proposed = pendingEdit
    ? toScreen(p.fitPoints[points.findIndex((q, i) => q !== p.fitPoints[i])])
    : undefined
  const colorByStop = new Map<number, Vehicle>()
  const paths = routes.map((r) => {
    r.stops.forEach((i) => colorByStop.set(i, r))
    const list = [0, ...r.stops, 0].map((i) => screen[i])
    return { ...r, list, d: 'M' + list.map((q) => `${q.x},${q.y}`).join('L') }
  })
  const active = drag ? undefined : (hover ?? selected)
  const dim = (id?: number) => active !== undefined && active !== id
  const faded = appointment?.stop && hover === undefined
  const spacing = 50 * view.scale * 2 ** Math.ceil(Math.log2(32 / (50 * view.scale)))
  const nodeSize = (small ? 3.65 : 5.4) * (points.length > 190 ? 0.75 : 1)
  const edited = editing !== undefined && points[editing]
  const depot = screen[0]
  return (
    <section className={`map ${disabled ? 'pending' : ''}`}>
      <svg
        ref={svg}
        className={`canvas ${mode}`}
        aria-label={
          appointment
            ? 'Route map. Select a delivery to edit its window. Arrow keys pan, plus or minus zoom, Home fits all.'
            : 'Route map. Arrow keys pan, plus or minus zoom, Home fits all. In add mode press Enter to add at center.'
        }
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            setMode('select')
            setDrag(undefined)
            gesture.current = null
            return
          }
          if (disabled) return
          if (e.key === 'Home') fitAll()
          else if (e.key === '+' || e.key === '=') zoom(1.3)
          else if (e.key === '-') zoom(1 / 1.3)
          else if (e.key === 'Enter' && mode === 'add') add({ x: w / 2, y: h / 2 })
          else if (e.key.startsWith('Arrow'))
            setView((v) => ({
              ...v,
              x: v.x + (e.key === 'ArrowLeft' ? 30 : e.key === 'ArrowRight' ? -30 : 0),
              y: v.y + (e.key === 'ArrowUp' ? 30 : e.key === 'ArrowDown' ? -30 : 0),
            }))
          else return
          e.preventDefault()
        }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={() => {
          gesture.current = null
          setDrag(undefined)
        }}
        onPointerLeave={() => {
          p.highlight()
          p.highlightStop()
        }}
      >
        <defs>
          <pattern
            id={grid}
            width={spacing}
            height={spacing}
            patternUnits="userSpaceOnUse"
            x={view.x}
            y={view.y}
          >
            <path d={`M0 ${spacing}V0H${spacing}`} fill="none" stroke="#e0e1d9" strokeWidth="1.15" />
            <circle r="1.7" fill="#c3c8be" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill={`url(#${grid})`} />
        <g className="plans" strokeLinejoin="round" strokeLinecap="round" fill="none">
          {paths
            .sort((a, b) => Number(dim(b.id)) - Number(dim(a.id)))
            .map(({ id, color, d, list }) => (
              <g key={id} opacity={dim(id) ? (faded ? 0.59 : 0.13) : 1} data-route={id}>
                <path d={d} stroke="#fffefa" strokeWidth={small ? 4.2 : 6.8} />
                <path
                  d={d}
                  stroke={color}
                  strokeWidth={(small ? 1.9 : 2.85) + (active === id ? 1 : 0)}
                />
                <path d={d} stroke="transparent" strokeWidth="13" />
                {selected === id &&
                  list.slice(1).map((q, i) => {
                    const a = list[i],
                      dx = q.x - a.x,
                      dy = q.y - a.y
                    return (
                      Math.hypot(dx, dy) > 38 && (
                        <path
                          key={i}
                          transform={`translate(${a.x + dx * 0.54},${a.y + dy * 0.54}) rotate(${(Math.atan2(dy, dx) * 180) / Math.PI})`}
                          d="M-4 -4L2 0L-4 4"
                          stroke={color}
                          strokeWidth="3"
                        />
                      )
                    )
                  })}
              </g>
            ))}
          {screen.map(({ x, y }, i) => {
            if (!i) return null
            const route = colorByStop.get(i),
              selectedNode = route && route.id === selected && !appointment?.stop
            const color = route?.color ?? '#82918b',
              hot = drag?.id === i || stop === i || i === editing || appointment?.stop === i
            const r = selectedNode ? 10 : hot ? nodeSize + 2 : nodeSize
            return (
              <g
                key={i}
                data-stop={i}
                data-route={route?.id}
                transform={`translate(${x},${y})`}
                opacity={dim(route?.id) && !hot ? (faded ? 0.76 : 0.19) : 1}
              >
                <circle r={small ? 11 : 10} fill="transparent" />
                {hot && <circle r={r + 5} stroke={color} strokeWidth={1.5} fill="white" />}
                <circle r={r} stroke="white" strokeWidth={small ? 1.35 : 1.9} fill={color} />
                {selectedNode && (
                  <text textAnchor="middle" y="3.5" fontSize="10" fontWeight="700" fill="white">
                    {route.stops.indexOf(i) + 1}
                  </text>
                )}
              </g>
            )
          })}
          <g data-stop="0" transform={`translate(${depot.x} ${depot.y}) scale(${small ? 0.78 : 1})`}>
            <rect
              x="-18"
              y="-18"
              width="36"
              height="36"
              rx="10"
              fill="#202b2a"
              stroke="white"
              strokeWidth="3"
            />
            <path d="M-8 7V-3L0 -8L8 -3V7H-8M-4 7V0H4V7M-4 3.5H4" stroke="white" strokeWidth="1.8" />
            <text
              y="34"
              textAnchor="middle"
              fontSize="12"
              fontWeight="700"
              stroke="#fafaf6"
              strokeWidth="4"
              paintOrder="stroke"
              fill="#202b2a"
            >
              Depot
            </text>
          </g>
          {appointment?.markers.map((m) => {
            const q = toScreen(m)
            return (
              <g
                key={m.id}
                data-marker={m.id}
                transform={`translate(${q.x} ${q.y})`}
                pointerEvents="none"
              >
                <rect
                  x="-9"
                  y="-9"
                  width="18"
                  height="18"
                  rx="5"
                  stroke="white"
                  strokeWidth="2"
                  fill={m.color}
                />
                <circle r="3" fill="white" />
              </g>
            )
          })}
          {appointment?.stop && (
            <g
              pointerEvents="none"
              transform={`translate(${Math.min(w - 30, Math.max(30, screen[appointment.stop].x))} ${screen[appointment.stop].y + (screen[appointment.stop].y < 98 && screen[appointment.stop].x < 300 ? 60 : 0)})`}
            >
              <rect x="-28" y="-41" width="56" height="22" rx="6" fill="#202927" />
              <text y="-26" textAnchor="middle" fontSize="11" fill="white" fontWeight="600">
                Stop {appointment.stop}
              </text>
            </g>
          )}
          {p.playing && <Playback paths={paths} done={p.stopReplay} />}
        </g>
        {proposed && (
          <circle cx={proposed.x} cy={proposed.y} r="8" fill="#087963" stroke="white" strokeWidth="2" />
        )}
      </svg>
      {p.children}
      <div className="tools floating">
        {modes
          .filter(([name]) => !appointment || name !== 'add')
          .map(([name, label, Icon]) => (
            <button
              key={name}
              title={label}
              aria-label={label}
              aria-pressed={mode === name}
              disabled={name === 'add' && points.length > 400}
              onClick={() => {
                setMode(name)
                if (!appointment) setEditing(undefined)
                p.highlight()
                svg.current?.focus()
              }}
            >
              <Icon />
            </button>
          ))}
        <hr />
        <button title="Undo" aria-label="Undo" disabled={!p.undo} onClick={p.undo}>
          <Undo2 />
        </button>
        <button title="Redo" aria-label="Redo" disabled={!p.redo} onClick={p.redo}>
          <Redo2 />
        </button>
      </div>
      <div className="zoom floating">
        <button title="Zoom out" aria-label="Zoom out" onClick={() => zoom(1 / 1.3)}>
          <Minus />
        </button>
        <button title="Zoom in" aria-label="Zoom in" onClick={() => zoom(1.3)}>
          <Plus />
        </button>
        <hr />
        <button onClick={fitAll}>
          <Maximize />
          Fit all
        </button>
      </div>
      {edited && editing !== undefined && (
        <form
          className="editor floating"
          onSubmit={(e) => {
            e.preventDefault()
            const data = new FormData(e.currentTarget)
            update(editing, {
              x: Number(data.get('x')),
              y: Number(data.get('y')),
              demand: Number(data.get('demand')),
            })
            setEditing(undefined)
          }}
          key={editing}
        >
          <div>
            <strong>
              {editing ? `Stop ${editing} · ${tag(colorByStop.get(editing)!.id)}` : 'Depot'}
            </strong>
            <button type="button" aria-label="Close editor" onClick={() => setEditing(undefined)}>
              <X />
            </button>
          </div>
          <div>
            {(['x', 'y', 'demand'] as const).map(
              (field) =>
                (editing > 0 || field !== 'demand') && (
                  <label key={field}>
                    {field === 'demand' ? 'Demand' : field.toUpperCase()}
                    <input
                      name={field}
                      required
                      type="number"
                      min={field === 'demand' ? 1 : -limit}
                      max={field === 'demand' ? p.capacity : limit}
                      defaultValue={edited[field]}
                    />
                  </label>
                ),
            )}
          </div>
          <div>
            {editing > 0 && (
              <button
                type="button"
                disabled={points.length <= 21}
                onClick={() => {
                  p.edit(points.filter((_, i) => i !== editing))
                  setEditing(undefined)
                }}
              >
                <Trash2 />
                Remove
              </button>
            )}
            <button className="dark">Apply</button>
          </div>
        </form>
      )}
      {!appointment && !edited && !disabled && (mode === 'add' || drag || stop !== undefined) && (
        <div className="map-note floating">
          {drag
            ? `Move ${drag.id ? 'stop ' + drag.id : 'depot'} · release to solve`
            : mode === 'add'
              ? 'Tap the map to add a delivery'
              : `Stop ${stop} · Demand ${points[stop!]?.demand}`}
        </div>
      )}
    </section>
  )
}
