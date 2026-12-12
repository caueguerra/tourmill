import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { Maximize, Minus, Plus, LockKeyhole } from 'lucide-react'
import { colors } from './vehicles.ts'
import type { XY } from './recording.ts'
import { projectBremen } from './roads.ts'
import type { Snapshot } from './replay.ts'

export type Focus = { truck?: number; order?: number }
export type Linked = { state: Snapshot; focus: Focus; pick: (focus: Focus) => void }
export const color = (id: number) => colors[id % colors.length]
export const label = (id: number) => (id ? `#${id}` : 'depot')
export function owner(s: Snapshot, id: number) {
  return (
    s.completed.get(id) ??
    s.trucks.find(
      (t) =>
        t.remaining.includes(id) ||
        t.onboard.includes(id) ||
        (t.lock?.kind === 'service' && t.lock.id === id),
    )?.id
  )
}
export function status(s: Snapshot, id: number) {
  if (s.completed.has(id)) return 'Completed'
  if (s.canceled.has(id)) return 'Canceled'
  if (s.rejected.has(id)) return 'Rejected'
  if (s.accepted.has(id)) return 'Accepted'
  return s.jobs.get(id)?.release ? 'Incoming' : 'Initial'
}
const empty = { x: 0, y: 0, k: 1 }
export function DispatchMap({ state: s, focus, pick }: Linked) {
  const ref = useRef<SVGSVGElement>(null)
  const [size, resize] = useState({ w: 900, h: 500 })
  const [view, setView] = useState(empty)
  const pan = useRef<{
    x: number
    y: number
    pointer: number
    view: typeof view
    dragged: boolean
  } | null>(null)
  const { w, h } = size
  const small = w < 620
  const selected = focus.truck ?? (focus.order ? owner(s, focus.order) : undefined)
  const follow = s.road && focus.truck !== undefined ? s.trucks[focus.truck] : undefined
  const [fx, fy] = follow ? projectBremen(follow.xy) : [0, 0]
  const legendSpace = small ? 138 : 104
  const roadScale = follow
    ? Math.min((w - 90) / (Math.abs(fx) + 2000), (h - legendSpace) / (Math.abs(fy) + 2400), 0.32)
    : Math.min((w - 44) / 12800, (h - legendSpace) / 11500)
  const scale =
    Math.max(
      0.001,
      s.road ? roadScale : Math.min((w - (small ? 44 : 132)) / 82, (h - (small ? 94 : 60)) / 80),
    ) * view.k
  const cx = w / 2 + view.x - (fx * scale) / 2,
    cy = h / 2 + view.y - (fy * scale) / 2 - (s.road ? (small ? 3 : 10) : small ? 7 : 0)
  const screen = (xy: XY) => {
    const [x, y] = s.road ? projectBremen(xy) : xy
    return [cx + x * scale, cy + y * scale] as XY
  }
  const [depotX, depotY] = screen(s.jobs.get(0)!.xy)
  const barMeters =
    [5000, 2000, 1000, 500, 200, 100, 50, 20, 10].find((m) => m * scale <= (small ? 58 : 90)) ?? 10
  useLayoutEffect(() => {
    if (s.road) setView(empty)
  }, [focus.truck, s.road])
  function fit() {
    setView(empty)
    if (s.road) pick({})
  }
  const point = (id: number) => screen(s.jobs.get(id)!.xy)
  const zoom = (factor: number) =>
    setView((v) => {
      const k = Math.max(0.75, Math.min(6, v.k * factor))
      return { x: (v.x * k) / v.k, y: (v.y * k) / v.k, k }
    })
  useLayoutEffect(() => {
    const svg = ref.current!
    const observer = new ResizeObserver(([r]) =>
      resize({ w: r.contentRect.width, h: r.contentRect.height }),
    )
    observer.observe(svg)
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      zoom(Math.exp(-e.deltaY * 0.001))
    }
    svg.addEventListener('wheel', wheel, { passive: false })
    return () => {
      observer.disconnect()
      svg.removeEventListener('wheel', wheel)
    }
  }, [])
  const incoming = s.finished ? [] : (s.batch?.incoming ?? [])
  function opacity(id: number) {
    if (selected !== undefined) return id === selected ? 1 : 0.17
    return s.exact && s.batch?.outcome?.changed.length && !s.trucks[id].changed ? 0.25 : 1
  }
  const spacing = s.road ? barMeters * scale : Math.max(16, 5 * scale)
  const badges: XY[] = s.road ? incoming.map(point) : []
  function badge(x: number, y: number) {
    const sx = x < cx ? -1 : 1,
      sy = y < cy ? -1 : 1
    const choices = [
      [sx, sy],
      [-sx, sy],
      [sx, -sy],
      [-sx, -sy],
      [0, sy * 1.7],
      [0, -sy * 1.7],
    ]
    const offsets = choices.map(([u, v]) => [u * (small ? 15 : 21), v * (small ? 15 : 18)])
    const [dx, dy] =
      offsets.find(([dx, dy]) =>
        badges.every(
          ([a, b]) =>
            Math.abs(x + dx - a) > (small ? 21 : 27) || Math.abs(y + dy - b) > (small ? 14 : 18),
        ),
      ) ?? offsets[0]
    badges.push([x + dx, y + dy])
    return `translate(${dx} ${dy}) scale(${small ? 0.78 : 1})`
  }
  function start(e: PointerEvent<SVGSVGElement>) {
    if (!e.isPrimary || e.button !== 0) return
    pan.current = { x: e.clientX, y: e.clientY, pointer: e.pointerId, view, dragged: false }
  }
  function move(e: PointerEvent<SVGSVGElement>) {
    const p = pan.current
    if (!p || e.pointerId !== p.pointer) return
    const x = e.clientX - p.x,
      y = e.clientY - p.y
    if (!p.dragged && Math.hypot(x, y) < 5) return
    e.currentTarget.setPointerCapture(e.pointerId)
    p.dragged = true
    setView({ ...p.view, x: p.view.x + x, y: p.view.y + y })
  }
  function line(from: XY, to: XY, style: string, key: string) {
    return <line key={key} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} className={style} />
  }
  return (
    <section className="map dispatch-map">
      <svg
        ref={ref}
        className="canvas"
        tabIndex={0}
        aria-label="Recorded routes. Drag to pan, plus or minus to zoom, Home to fit. Select trucks and orders in the timeline or event details."
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={() => {
          pan.current = null
        }}
        onPointerCancel={() => {
          pan.current = null
        }}
        onKeyDown={(e) => {
          if (e.key === 'Home') fit()
          else if (e.key === '+' || e.key === '=') zoom(1.3)
          else if (e.key === '-') zoom(1 / 1.3)
          else return
          e.preventDefault()
        }}
        onClick={(e) => {
          const el = (e.target as Element).closest<SVGElement>('[data-truck],[data-order]')
          if (el?.dataset.order) pick({ order: +el.dataset.order })
          else if (el?.dataset.truck) pick({ truck: +el.dataset.truck })
          else pick({})
        }}
      >
        <defs>
          <pattern
            id="dispatch-grid"
            width={spacing}
            height={spacing}
            x={cx}
            y={cy}
            patternUnits="userSpaceOnUse"
          >
            <path d={`M0 ${spacing}V0H${spacing}`} stroke="#dedfd6" fill="none" />
            <circle r="1.6" fill="#bdc4ba" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#dispatch-grid)" />
        {s.road ? (
          <g
            transform={`translate(${cx} ${cy}) scale(${scale})`}
            fill="none"
            strokeLinejoin="round"
            strokeLinecap="round"
          >
            {(['driven', 'planned', 'commit'] as const).map((layer) =>
              s.trucks.map((t) => {
                const paths =
                  layer === 'commit'
                    ? [t.lockedPoints]
                    : (layer === 'driven' ? t.executed : t.queued).map((a) => a.points)
                return (
                  <g key={layer + t.id} data-truck={t.id} opacity={opacity(t.id)} stroke={color(t.id)}>
                    {paths.map(
                      (points, i) =>
                        points && (
                          <g key={i}>
                            {layer !== 'driven' && (
                              <polyline
                                points={points}
                                className={layer + '-under'}
                                vectorEffect="non-scaling-stroke"
                              />
                            )}
                            <polyline
                              points={points}
                              className={layer}
                              vectorEffect="non-scaling-stroke"
                            />
                          </g>
                        ),
                    )}
                  </g>
                )
              }),
            )}
          </g>
        ) : (
          s.trucks.map((t) => (
            <g
              key={t.id}
              data-truck={t.id}
              stroke={color(t.id)}
              opacity={opacity(t.id)}
              strokeLinecap="round"
            >
              {t.executed.map(
                (a, i) =>
                  a.kind === 'travel' &&
                  line(
                    point(a.origin!),
                    i === t.executed.length - 1 && t.lock?.kind === 'travel'
                      ? screen(t.xy)
                      : point(a.id),
                    'driven',
                    'h' + i,
                  ),
              )}
              {t.queued.map(
                (a, i) => a.kind === 'travel' && line(point(a.origin!), point(a.id), 'planned', 'q' + i),
              )}
              {t.lock?.kind === 'travel' && (
                <>
                  {line(screen(t.xy), point(t.lock.dest), 'commit-under', 'u')}
                  {line(screen(t.xy), point(t.lock.dest), 'commit', 'l')}
                </>
              )}
            </g>
          ))
        )}
        {[...s.jobs.values()]
          .filter(
            (j) => j.id && (!s.rejected.has(j.id) || incoming.includes(j.id) || focus.order === j.id),
          )
          .sort((a, b) => Number(incoming.includes(a.id)) - Number(incoming.includes(b.id)))
          .map((j) => {
            const { id } = j,
              [x, y] = point(id),
              done = s.completed.has(id),
              isNew = incoming.includes(id),
              bad = s.canceled.has(id) || s.rejected.has(id),
              truck = owner(s, id),
              hot = focus.order === id
            const ink = bad ? '#a74838' : truck === undefined ? '#a66510' : color(truck)
            const r = s.road ? (small ? 2.7 : 4) : small ? 3.5 : 5
            return (
              <g
                key={id}
                data-order={id}
                transform={`translate(${x} ${y})`}
                opacity={hot || isNew || truck === undefined ? 1 : opacity(truck)}
              >
                <title>
                  Order {id} · {status(s, id)} · {j.demand} units · {j.open}–{j.due} min
                  {truck !== undefined ? ` · T${truck}` : ''}
                </title>
                <circle r={small ? 7 : 9} fill="transparent" />
                {hot && <circle r={14} fill="none" stroke="#1f2927" strokeWidth="2" />}
                {done ? (
                  <g opacity=".65">
                    <circle r={r} stroke={ink} fill="white" />
                    <path d="M-2 0L-.5 1.7L2.6 -1.8" fill="none" stroke={ink} strokeWidth="1.3" />
                  </g>
                ) : bad ? (
                  <g>
                    <circle r={r + 2} fill="#fffaf5" stroke={ink} />
                    <path d="M-3 -3L3 3M-3 3L3 -3" stroke={ink} strokeWidth="2" />
                  </g>
                ) : isNew ? (
                  <g>
                    <rect
                      width={2 * r + 4}
                      height={2 * r + 4}
                      x={-r - 2}
                      y={-r - 2}
                      rx="3"
                      transform="rotate(45)"
                      stroke={ink}
                      strokeWidth="1.7"
                      fill={s.pending ? '#fff2ce' : ink}
                    />
                    <path d="M-3 0H3M0 -3V3" stroke={s.pending ? ink : 'white'} strokeWidth="1.8" />
                  </g>
                ) : (
                  <circle r={r} fill={ink} stroke="white" strokeWidth="1.6" />
                )}
                {s.batch?.outcome?.disrupted.includes(id) && (
                  <circle
                    r={r + 4}
                    stroke="#222e2a"
                    strokeDasharray="3 2"
                    strokeWidth="1.5"
                    fill="none"
                  />
                )}
              </g>
            )
          })}
        <g transform={`translate(${depotX} ${depotY})`}>
          <rect
            x="-13"
            y="-13"
            width="26"
            height="26"
            rx="7"
            fill="#202927"
            stroke="white"
            strokeWidth="2"
          />
          <path d="M-7 6V-2L0 -7L7 -2V6H-7M-3 6V0H3V6" fill="none" stroke="white" strokeWidth="1.6" />
          <title>Depot · {s.reload}-minute turnaround</title>
        </g>
        {s.trucks.map((t) => {
          const [x, y] = screen(t.xy)
          if (!t.node && !t.lock && selected !== t.id) return null
          const transform = badge(x, y)
          return (
            <g
              key={t.id}
              data-truck={t.id}
              transform={`translate(${x} ${y})`}
              opacity={selected !== undefined && selected !== t.id ? 0.4 : 1}
            >
              <title>
                T{t.id} · {t.load} onboard · {truckStatus(t)}
              </title>
              <circle r={small ? 6 : 8} fill={color(t.id)} stroke="white" strokeWidth="2.5" />
              <g transform={transform}>
                <rect
                  x="-16"
                  y="-10"
                  rx="5"
                  width="32"
                  height="20"
                  fill={color(t.id)}
                  stroke="white"
                  strokeWidth="1.5"
                />
                <text fontSize="11" fontWeight="700" fill="white" textAnchor="middle" y="4">
                  T{t.id}
                </text>
              </g>
            </g>
          )
        })}
      </svg>
      {s.road && (
        <>
          <div className="north" aria-label="North is up">
            N
            <svg width="15" height="19" viewBox="0 0 16 20" aria-hidden="true">
              <path d="M8 1L15 18L8 14L1 18Z" fill="#273930" />
            </svg>
          </div>
          <div className="scale-bar">
            {barMeters >= 1000 ? `${barMeters / 1000} km` : `${barMeters} m`}
            <i style={{ width: barMeters * scale }} />
          </div>
          <div className="road-context">
            Bremen · Real streets · Synthetic orders · Static travel times
          </div>
          <div className="osm-credit">
            <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
              © OpenStreetMap contributors
            </a>{' '}
            · Geofabrik ·{' '}
            <a href="https://opendatacommons.org/licenses/odbl/1-0/" target="_blank" rel="noreferrer">
              ODbL 1.0
            </a>
          </div>
        </>
      )}
      <div className="map-key floating">
        <span>
          <i className="key-past" />
          Driven
        </span>
        <span>
          <LockKeyhole />
          Locked
        </span>
        <span>
          <i className="key-next" />
          Planned
        </span>
        <span>
          <b>✓</b>Done
        </span>
        <span>
          <b>＋</b>New
        </span>
        <span>
          <b>×</b>Closed
        </span>
      </div>
      <div className="zoom floating">
        <button aria-label="Zoom out" onClick={() => zoom(1 / 1.3)}>
          <Minus />
        </button>
        <button aria-label="Zoom in" onClick={() => zoom(1.3)}>
          <Plus />
        </button>
        <button onClick={fit}>
          <Maximize />
          {s.road ? 'Fleet view' : 'Fit all'}
        </button>
      </div>
    </section>
  )
}
export function truckStatus(t: Snapshot['trucks'][number]) {
  if (t.lock?.kind === 'travel') return `Locked → ${label(t.lock.dest)}`
  if (t.lock?.kind === 'service') return `Serving #${t.lock.id} · locked`
  if (t.queued[0]?.kind === 'wait') return `Waiting at #${t.node}`
  if (t.queued[0]?.kind === 'reload') return 'Turnaround'
  return 'At depot'
}
