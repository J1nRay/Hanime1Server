import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createPinia } from 'pinia'
import { createServer } from 'vite'

test('固定栏目复用首页查询，支持动态栏目、刷新恢复和全部取消', async (t) => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  let saved = ''
  globalThis.localStorage = {
    getItem: () => saved,
    setItem: (_, value) => { saved = value },
  }
  t.after(() => { delete globalThis.localStorage })
  const { useChannels, channelLink, channelOf } = await server.ssrLoadModule('/src/stores/channels.ts')
  const store = useChannels(createPinia())
  assert.equal(store.pins[0].title, '里番')
  assert.deepEqual(channelLink(store.pins[0].query), {
    path: '/search', query: { genre: '裏番' },
  })
  const section = { key: 'section_7', title: 'Motion Anime', query: 'genre=Motion+Anime&tags%5B%5D=A' }
  store.toggle(channelOf(section))
  store.refresh([{ key: 'latest', title: '最新里番', query: 'genre=裏番&sort=最新上傳' }])
  const restored = useChannels(createPinia())
  assert.equal(restored.pins[0].query, 'genre=裏番&sort=最新上傳')
  assert.deepEqual(channelLink(restored.pins.at(-1).query).query, { genre: 'Motion Anime', tags: ['A'] })
  restored.toggle(channelOf({ ...section, key: 'section_2' }))
  assert.equal(restored.pins.length, 6)
  for (const item of restored.pins) restored.toggle(item)
  assert.equal(useChannels(createPinia()).pins.length, 0)
  saved = 'invalid'
  assert.equal(useChannels(createPinia()).pins[0].key, 'latest')
})


test('默认栏目、旧配置迁移和自定义排序不改变原站查询值', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { useChannels, channelOf, channelLink, genreTitle } = await server.ssrLoadModule('/src/stores/channels.ts')
  const saved = new Map()
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    getItem: key => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value),
  } })
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original)
    else delete globalThis.localStorage
  })
  const channels = useChannels(createPinia())
  assert.deepEqual(channels.pins.map(c => c.title), ['里番', '泡面番', 'MMD', 'AI生成', '新番', '新番预告'])
  assert.equal(channelLink(channels.pins[1].query).query.genre, '泡麵番')
  assert.equal(channelLink(channels.pins[4].query).path, '/releases')
  assert.equal(genreTitle('新番預告'), '新番预告')
  const motion = channelOf({ key: 'section_4', title: 'Motion Anime', query: 'genre=Motion+Anime' })
  channels.toggle(motion)
  channels.move(6, 0)
  const reloaded = useChannels(createPinia())
  assert.equal(reloaded.pins[0].title, 'Motion Anime')
  reloaded.reset()
  assert.equal(reloaded.pins.length, 6)
  saved.delete('h1:channels:v2')
  saved.set('h1:channels:v1', JSON.stringify([motion]))
  assert.deepEqual(useChannels(createPinia()).pins.map(c => c.key), [motion.key, 'releases'])
})
