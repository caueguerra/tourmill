import { execFile } from 'node:child_process'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { join, extname } from 'node:path'
import { validate, type Scenario } from './scenario.ts'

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

function invoke(input: Scenario, signal: AbortSignal) {
  const { seed, budget, capacity, points } = input
  return new Promise<string>((resolve, reject) => {
    const child = execFile(
      executable,
      [String(seed), '--ms', String(budget)],
      { signal, timeout: 3500, maxBuffer: 64 * 1024, killSignal: 'SIGKILL' },
      (err, stdout) => (err ? reject(err) : resolve(stdout)),
    )
    child.stdin
      ?.on('error', reject)
      .end([capacity, ...points.map((p) => `${p.x} ${p.y} ${p.demand}`)].join('\n'))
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
    if (url !== '/solve' || req.method !== 'POST') return reply(404, 'Not found.')
    if (req.headers.origin !== `http://${authority}`) return reply(403, 'Invalid origin.')
    if (req.headers['content-type'] !== 'application/json') return reply(415, 'Expected JSON.')
    if (Number(req.headers['content-length']) > maxBody) return reply(413, 'Scenario too large.')
    let input: Scenario
    try {
      let body = ''
      for await (const chunk of req) {
        body += chunk.toString('latin1')
        if (body.length > maxBody) return reply(413, 'Scenario too large.')
      }
      input = validate(JSON.parse(body))
    } catch {
      return reply(400, 'Invalid scenario. Check delivery count, capacity, demands and budget.')
    }
    if (active >= 2) return reply(429, 'Solver busy. Wait a second and retry.')
    const controller = new AbortController()
    res.once('close', () => controller.abort())
    active++
    try {
      reply(200, await invoke(input, controller.signal))
    } catch {
      if (!res.destroyed)
        reply(503, 'Native solver failed or timed out. Restart npm start or reduce the number of stops.')
    } finally {
      active--
    }
  })
  server.maxConnections = 24
  server.setTimeout(6000)
  return server
}

if (import.meta.main)
  playground().listen(4173, host, () => console.log(`Tourmill Playground → http://${host}:4173/`))
