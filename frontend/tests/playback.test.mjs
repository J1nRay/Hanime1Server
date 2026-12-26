import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createServer } from 'vite'

test('配对地址保留端口、外部域名和 HTTPS', async (t) => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { pairingOrigins } = await server.ssrLoadModule('/src/utils/remote.ts')
  const ips = ['192.168.1.2', '10.0.0.8']
  assert.deepEqual(pairingOrigins('http://127.0.0.1:8000', ips), [
    'http://192.168.1.2:8000', 'http://10.0.0.8:8000', 'http://127.0.0.1:8000',
  ])
  assert.deepEqual(pairingOrigins('https://example.org', ips), ['https://example.org'])
  assert.deepEqual(pairingOrigins('http://localhost', []), ['http://localhost'])
})

test('批量删除规则保留未勾选内容，存储失败时报告失败', async (t) => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const rules = await server.ssrLoadModule('/src/utils/playbackRules.ts')
  let saved = ''
  globalThis.localStorage = {
    getItem: () => saved,
    setItem: (_, value) => { saved = value },
  }
  t.after(() => { delete globalThis.localStorage })
  const rule = { introEnd: 15, outroOffset: 0, autoIntro: true, autoOutro: false }
  rules.saveSkipRule('series', '1', 'S', rule)
  for (const id of ['1', '2']) rules.saveSkipRule('video', id, 'S', rule)
  assert.equal(rules.listSkipRules().length, 3)
  assert.equal(rules.removeSkipRules(['video:1', 'video:2']), true)
  assert.equal(rules.resolveSkipRule('1', 'S').source, 'series')
  globalThis.localStorage.setItem = () => { throw Error('denied') }
  assert.equal(rules.removeSkipRules(['series:S']), false)
  assert.equal(rules.listSkipRules().length, 1)
})
