import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createPinia } from 'pinia'
import { createServer } from 'vite'

test('正式版比较、每日节流、跨重启、关闭后手动检查和失败处理', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { useUpdates, newer } = await server.ssrLoadModule('/src/stores/updates.ts')
  assert(newer('v1.10.0', '1.9.9'))
  for (const tag of ['1.0.0', 'v0.9.9', 'v2.0.0-beta', '../main']) assert(!newer(tag, '1.0.0'))
  let calls = 0, saved = null
  globalThis.window = globalThis
  globalThis.document = { hidden: false }
  globalThis.localStorage = { getItem: () => saved, setItem: (_, s) => { saved = s } }
  t.mock.method(globalThis, 'fetch', async () => {
    calls++
    if (calls === 3) throw Error()
    return Response.json({ tag_name: 'v99.0.0' })
  })
  const first = useUpdates(createPinia())
  await first.check()
  assert(first.available)
  const next = useUpdates(createPinia())
  await next.check()
  assert.equal(calls, 1)
  saved = JSON.stringify({ ...next.state, checked: Date.now() - 86400000 })
  await next.check()
  assert.equal(calls, 2)
  next.toggle(false)
  const disabled = useUpdates(createPinia())
  assert(!disabled.state.enabled)
  await disabled.check()
  assert.equal(calls, 2)
  await disabled.check(true)
  assert.equal(calls, 3)
  assert.equal(disabled.state.tag, '')
})
