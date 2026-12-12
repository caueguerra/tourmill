import { Copy, Layers, ChevronDown, RotateCcw, Share2 } from 'lucide-react'
import mark from './mark.svg?no-inline'

export type ModeProps = { timed: boolean; switchMode: (timed: boolean) => void; hash: string }
export function Header({
  timed,
  switchMode,
  preset,
  names,
  choose,
  reset,
  share,
  copied,
}: ModeProps & {
  preset: number
  names: string[]
  choose: (n: number) => void
  reset: () => void
  share: () => void
  copied: boolean
}) {
  return (
    <header>
      <div className="brand">
        <img src={mark} width="34" height="34" alt="" />
        Tourmill<span>Routing playground</span>
      </div>
      <div className="mode-picker" role="group" aria-label="Routing mode">
        <button aria-pressed={!timed} onClick={() => switchMode(false)}>
          Capacity
        </button>
        <button aria-pressed={timed} onClick={() => switchMode(true)}>
          Time windows
        </button>
      </div>
      <label className="preset">
        <Layers />
        <select aria-label="Scenario" value={preset} onChange={(e) => choose(+e.target.value)}>
          {names.map((name, i) => (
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
          {copied ? <Copy /> : <Share2 />}Share
        </button>
      </div>
    </header>
  )
}
export async function copyScenario(hash: string) {
  history.replaceState(null, '', hash)
  try {
    await navigator.clipboard.writeText(location.href)
    return 'Scenario link copied'
  } catch {
    return 'Copy the scenario link from the address bar.'
  }
}
