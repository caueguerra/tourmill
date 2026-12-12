import { execFile } from 'node:child_process'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { join, extname } from 'node:path'
import { validate, type Scenario } from './scenario.ts'
import { validateTimed, type TimedInput } from './windows.ts'

const executable = join(import.meta.dirname, 'target/release/tourmill')
const types: Record<string, string> = {
  '.html': 'text/html',
  '.css': 'text/css',
  '.js': 'text/javascript',
  '.woff2': 'font/woff2',
  '.svg': 'image/svg+xml',
}
const host = '127.0.0.1'
const maxBody = 24 * 1024

class SolverFailure extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
function invoke(input: Scenario | TimedInput, signal: AbortSignal) {
  const { seed, capacity } = input
  const timed = 'fleet' in input
  const args = timed ? ['vrptw', String(seed)] : [String(seed), '--ms', String(input.budget)]
  const lines = timed
    ? [
        `${input.fleet} ${capacity} ${input.points.length}`,
        ...input.points.map((p) => `${p.x} ${p.y} ${p.demand} ${p.ready} ${p.due} ${p.service}`),
      ]
    : [capacity, ...input.points.map((p) => `${p.x} ${p.y} ${p.demand}`)]
  return new Promise<string | null>((resolve, reject) => {
    const child = execFile(
      executable,
      args,
      { signal, timeout: 3500, maxBuffer: 64 * 1024, killSignal: 'SIGKILL' },
      (err, stdout, stderr) => {
        if (!err) return resolve(stdout)
        if (
          timed &&
          err.code === 101 &&
          stdout.trim() === 'READY' &&
          /^no feasible incumbent$/m.test(stderr)
        )
          return resolve(null) // Only the CLI's explicit no-incumbent outcome.
        if (err.killed && err.signal === 'SIGKILL' && !signal.aborted)
          return reject(
            new SolverFailure(504, 'Native solver timed out. Retry or simplify the scenario.'),
          )
        reject(err)
      },
    )
    child.stdin?.on('error', reject).end(lines.join('\n'))
  })
}

export function playground() {
  let active = 0
  const server = createServer({ requestTimeout: 5000, headersTimeout: 5000 }, async (req, res) => {
    const authority = `${host}:${req.socket.localPort}`
    const reply = (code: number, body: string | Buffer, type = 'text/plain') => {
      res.writeHead(code, {
        'Content-Type': type,
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy':
          "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
      })
      res.end(body)
    }
    const url = req.url ?? ''
    if (
      req.headers.host !== authority ||
      (req.headers.origin && req.headers.origin !== `http://${authority}`)
    )
      return reply(403, 'Local requests only.')
    if (req.method === 'GET' && (url === '/' || /^\/assets\/[\w.-]+\.(js|css|woff2|svg)$/.test(url))) {
      const file = url === '/' ? 'index.html' : url
      try {
        return reply(200, await readFile(join(import.meta.dirname, 'dist', file)), types[extname(file)])
      } catch {
        return reply(404, 'Missing assets. Run npm start in demo/.')
      }
    }
    if ((url !== '/solve' && url !== '/solve/windows') || req.method !== 'POST')
      return reply(404, 'Not found.')
    if (req.headers.origin !== `http://${authority}`) return reply(403, 'Invalid origin.')
    if (req.headers['content-type'] !== 'application/json') return reply(415, 'Expected JSON.')
    if (Number(req.headers['content-length']) > maxBody) return reply(413, 'Scenario too large.')
    let input: Scenario | TimedInput
    try {
      let body = ''
      for await (const chunk of req) {
        body += chunk.toString('latin1')
        if (body.length > maxBody) return reply(413, 'Scenario too large.')
      }
      input = url === '/solve/windows' ? validateTimed(JSON.parse(body)) : validate(JSON.parse(body))
    } catch {
      return reply(
        400,
        url === '/solve/windows'
          ? 'Invalid schedule. Check depot hours, windows, fleet and capacity.'
          : 'Invalid scenario. Check delivery count, capacity, demands and budget.',
      )
    }
    if (active >= 2) return reply(429, 'Solver busy. Wait a second and retry.')
    const controller = new AbortController()
    res.once('close', () => controller.abort())
    active++
    try {
      const report = await invoke(input, controller.signal)
      if (report === null) reply(204, '')
      else reply(200, report)
    } catch (error) {
      if (!res.destroyed) {
        if (error instanceof SolverFailure) reply(error.status, error.message)
        else reply(503, 'Native solver process failed. Restart npm start and retry.')
      }
    } finally {
      active--
    }
  })
  server.maxConnections = 24
  server.setTimeout(6000)
  return server
}

if (import.meta.main) {
  const port = Number(process.env.TOURMILL_DEMO_PORT ?? 4173)
  if (!Number.isInteger(port) || port < 1024 || port > 65535)
    throw Error('TOURMILL_DEMO_PORT must be 1024–65535.')
  playground().listen(port, host, () => console.log(`Tourmill Playground → http://${host}:${port}/`))
}
