import { test } from 'node:test'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { playground } from '../server.ts'
import { generate } from '../scenario.ts'
import { parse } from '../solver.ts'

test('loopback endpoint rejects invalid requests and runs the actual release CLI', async (t) => {
  const server = playground().listen(0, '127.0.0.1')
  t.after(() => server.close())
  await once(server, 'listening')
  const address = server.address()
  assert.ok(address && typeof address !== 'string')
  const origin = `http://127.0.0.1:${address.port}`
  const post = (body: string, from = origin, mime = 'application/json') =>
    fetch(origin + '/solve', { method: 'POST', headers: { Origin: from, 'Content-Type': mime }, body })
  assert.equal((await post('{}', 'https://other.example')).status, 403)
  assert.equal((await post('{}', origin, 'text/plain')).status, 415)
  assert.equal((await post('x'.repeat(25000))).status, 413)
  assert.equal((await post('{')).status, 400)
  assert.equal((await post(JSON.stringify({ ...generate(), seed: '9; echo' }))).status, 400)
  for (const s of [generate(), generate(2, 17, 400, 50), generate(3, 42, 20, 50)]) {
    const response = await post(JSON.stringify(s))
    assert.equal(response.status, 200)
    const result = parse(s, await response.text())
    assert.ok(result.moves > 0 && result.elapsed > 0 && result.after.cost > 0)
    assert.equal(result.before.routes.flatMap((r) => r.stops).length, s.points.length - 1)
  }
})
