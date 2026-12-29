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

test('跳转步长默认为 5 秒，仅允许 1–600 的整数', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { seekStep } = await server.ssrLoadModule('/src/utils/autoplay.ts')
  for (const raw of [null, '', 'bad', '0', '-1', '2.5', '601']) assert.equal(seekStep(raw), 5)
  for (const raw of ['1', '12', '600']) assert.equal(seekStep(raw), Number(raw))
})

test('本地选播保留勾选顺序、指定起点与本地来源，退出清空', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { createPinia } = await import('pinia')
  const { useDownloadsStore, groupDownloads } = await server.ssrLoadModule('/src/stores/downloads.ts')
  const { localItem, localDetail, pickNextItem } = await server.ssrLoadModule('/src/utils/autoplay.ts')
  const store = useDownloadsStore(createPinia())
  const records = ['3', '4', '2', '1'].map(video_id => ({
    video_id, filename: video_id + '.mp4', status: video_id === '4' ? 'paused' : 'completed',
  }))
  const items = groupDownloads(records, '').completed.map(localItem)
  assert.equal(localDetail(records[0]).title, '3.mp4')
  const target = store.startQueue(items, '2', true)
  assert.equal(target.path, '/video/2')
  assert.equal(target.query.local, '1')
  assert.equal(target.query.play, '1')
  assert.equal(target.query.queue, store.playback.key)
  const options = { loopMode: 'sequential', skipWatched: false, isWatched: () => false }
  const queue = store.playback.items
  assert.deepEqual(queue.map(item => item.video_id), ['3', '2', '1'])
  assert.equal(pickNextItem(queue, '2', 1, options).item.video_id, '1')
  assert.equal(pickNextItem(queue, '1', 1, options), null)
  store.disconnect()
  assert.equal(store.playback, null)
})
