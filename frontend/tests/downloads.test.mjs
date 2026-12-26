import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createPinia } from 'pinia'
import { createServer } from 'vite'

test('退出登录后忽略未完成的下载请求，重连后忽略旧轮询', async (t) => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { useDownloadsStore } = await server.ssrLoadModule('/src/stores/downloads.ts')
  const { downloadApi } = await server.ssrLoadModule('/src/api/index.ts')
  const store = useDownloadsStore(createPinia())
  const sockets = []
  globalThis.window = { location: { protocol: 'http:', host: 'localhost' } }
  globalThis.WebSocket = class {
    constructor() { sockets.push(this) }
    close() {}
  }
  let sendList
  downloadApi.list = () => new Promise((resolve) => { sendList = resolve })
  downloadApi.power = async () => ({ pending: true })
  const boot = store.init()
  store.disconnect()
  sendList([{ video_id: 'old' }])
  await boot
  assert.equal(store.loaded, false)
  assert.equal(store.power, null)
  assert.equal(sockets.length, 0)

  const login = store.init()
  sendList([])
  await login
  const poll = store.fetchAll()
  sockets[0].onmessage({ data: JSON.stringify({ type: 'snapshot', data: [{ video_id: 'current' }] }) })
  sendList([])
  await poll
  assert.deepEqual(store.list.map((item) => item.video_id), ['current'])
  store.disconnect()
})


test('下载搜索按标题、系列、文件名和 ID 分组，保留队列顺序', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { groupDownloads } = await server.ssrLoadModule('/src/stores/downloads.ts')
  const tasks = [
    { title: '测试 A', status: 'queued' }, { series_title: '测试 B', status: 'paused' },
    { filename: '测试 C.mp4', status: 'completed' }, { video_id: 'VidD', status: 'failed' },
  ]
  assert.deepEqual(groupDownloads(tasks, '  测试 '), {
    all: tasks.slice(0, 3), active: tasks.slice(0, 2), completed: [tasks[2]], failed: [],
  })
  assert.deepEqual(groupDownloads(tasks, 'VIDD').failed, [tasks[3]])
  assert.deepEqual(groupDownloads(tasks, '').all, tasks)
})
