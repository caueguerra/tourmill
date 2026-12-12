import { spawn, spawnSync } from 'node:child_process'
import { join } from 'node:path'
import type { Inputs } from './econ-settings.ts'

const bridge = join(import.meta.dirname, 'economic_bridge.py')
const args = ['-I', '-B', bridge]
export const recovery =
  'Native re-run unavailable. Install Python 3.10+ and Rust stable, then restart npm start in demo/.'
export function ready() {
  if (process.platform === 'win32' || process.env.TOURMILL_REPLAY_ONLY === '1') return false
  return spawnSync('python3', [...args, '--check'], { timeout: 3000, stdio: 'ignore' }).status === 0
}

// POSIX process group: closing the request kills both the bridge and any
// currently running batch. Keep the concurrency slot until the group exits.
export function simulate(input: Inputs, signal: AbortSignal) {
  return new Promise<string>((resolve, reject) => {
    signal.throwIfAborted()
    const child = spawn('python3', args, {
      cwd: import.meta.dirname,
      detached: true,
      stdio: ['pipe', 'pipe', 'ignore'],
    })
    let size = 0,
      failure: Error | undefined
    const chunks: Buffer[] = []
    function stop() {
      if (child.pid === undefined || child.exitCode !== null || child.signalCode !== null) return
      try {
        process.kill(-child.pid, 'SIGKILL')
      } catch {
        child.kill('SIGKILL')
      }
    }
    const timer = setTimeout(() => {
      failure = Error('Economic re-run timed out. Retry when the machine is idle.')
      stop()
    }, 8000)
    signal.addEventListener('abort', stop, { once: true })
    child.stdout.on('data', (chunk: Buffer) => {
      size += chunk.length
      if (size > 512 * 1024) {
        failure = Error('Economic response too large.')
        stop()
      } else chunks.push(chunk)
    })
    child.on('error', () => {
      failure = Error(recovery)
    })
    child.stdin.on('error', stop)
    child.on('close', (code) => {
      clearTimeout(timer)
      signal.removeEventListener('abort', stop)
      if (signal.aborted) return reject(signal.reason)
      if (failure || code !== 0)
        return reject(
          failure ??
            Error('Native day failed verification or missed a deadline. Retry or restart npm start.'),
        )
      resolve(Buffer.concat(chunks).toString())
    })
    child.stdin.end(JSON.stringify(input))
  })
}
