import { Copy, Layers, ChevronDown, RotateCcw, Share2 } from 'lucide-react'
import mark from './mark.svg?no-inline'

export type Mode = 'capacity' | 'windows' | 'dispatch' | 'economics'
export type ModeProps = { mode: Mode; switchMode: (mode: Mode) => void; hash: string }
export function Header({
  mode,
  switchMode,
  preset,
  names,
  choose,
  reset,
  share,
  copied,
}: ModeProps & {
  preset?: number
  names?: string[]
  choose?: (n: number) => void
  reset: () => void
  share: () => void
  copied: boolean
}) {
  return (
    <header data-mode={mode}>
      <div className="brand">
        <img src={mark} width="34" height="34" alt="" />
        Tourmill<span>Routing playground</span>
      </div>
      <div className="mode-picker" role="group" aria-label="Routing mode">
        {(['capacity', 'windows', 'dispatch', 'economics'] as const).map((key, i) => (
          <button key={key} aria-pressed={mode === key} onClick={() => switchMode(key)}>
            {['Capacity', 'Time windows', 'Dispatch replay', 'Economics'][i]}
          </button>
        ))}
      </div>
      {names && choose ? (
        <label className="preset">
          <Layers />
          <select
            aria-label={mode === 'dispatch' ? 'Recording' : 'Scenario'}
            value={preset}
            onChange={(e) => choose(+e.target.value)}
          >
            {names.map((name, i) => (
              <option value={i} key={name}>
                {name}
              </option>
            ))}
          </select>
          <ChevronDown />
        </label>
      ) : (
        <span className="record-label">
          {mode === 'economics' ? 'Synthetic USD · econ-dev-04' : 'Recorded simulation · dev-03'}
        </span>
      )}
      <div className="actions">
        <button onClick={reset}>
          <RotateCcw />
          {mode === 'dispatch' ? 'Start of day' : 'Reset'}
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
