import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createServer } from 'vite'

test('栏目搜索保留原始标签、排序、时长加号及分页，兼容旧链接', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { siteQueryToRoute, parseSearchRoute, buildSearchQuery, stateToApiParams } =
    await server.ssrLoadModule('/src/utils/siteQuery.ts')
  const { buildQuery } = await server.ssrLoadModule('/src/api/http.ts')
  const sample = 'query=&type=&genre=%E8%A3%8F%E7%95%AA&tags%5B%5D=%E7%84%A1%E7%A2%BC&sort=&date=&duration='
  assert.deepEqual(siteQueryToRoute(sample), { genre: '裏番', tags: ['無碼'] })
  const state = parseSearchRoute({
    genre: '裏番', 'tags[]': ['無碼', '後宮'], 'tags[1]': '無碼', query: 'A+B',
    sort: '本週排行', duration: '10 分鐘 +', page: '2',
  })
  assert.deepEqual(parseSearchRoute(buildSearchQuery(state)), state)
  const request = new URLSearchParams(buildQuery(stateToApiParams(state)))
  assert.deepEqual(request.getAll('tags'), ['無碼', '後宮'])
  assert.equal(request.get('duration'), '10 分鐘 +')
  assert.equal(request.get('query'), 'A+B')
  assert.equal(request.get('genre'), '裏番')
  assert.equal(request.get('sort'), '本週排行')
  assert.equal(request.get('page'), '2')
})


test('热门标签兼容旧服务，保留新版表单原值并跳过歧义显示名', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { prepareTagAliases } = await server.ssrLoadModule('/src/utils/siteQuery.ts')
  const items = ['无码', 'AI解码', '短发', '未知'].map(label => ({ label, value: label }))
  const aliases = prepareTagAliases({ tags: [{ items }] })
  assert.deepEqual(items.map(i => i.value), ['無碼', 'AI解碼', '短髮', '未知'])
  assert.equal(aliases.get('无码'), '無碼')
  const current = [{ label: '无码', value: '无码' }, { label: '同名', value: 'A' }, { label: '同名', value: 'B' }]
  const map = prepareTagAliases({ durations: [], tags: [{ items: current }] })
  assert.equal(current[0].value, '无码')
  assert.equal(map.get('同名') ?? '同名', '同名')
})


test('新番按年月、类型、页码请求，全部类型不传站内标记', async t => {
  const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, ws: false } })
  t.after(() => server.close())
  const { releaseParams } = await server.ssrLoadModule('/src/utils/siteQuery.ts')
  const today = new Date(2026, 0, 15)
  assert.deepEqual(releaseParams({ year: '2025', month: '12', page: '3', genre: '泡麵番' }, today),
    { year: 2025, month: 12, page: 3, genre: '泡麵番', sort: '最新上市' })
  assert.deepEqual(releaseParams({ year: '2026', month: '2', page: '-1' }, today),
    { year: 2026, month: 1, page: 1, genre: '裏番', sort: '最新上市' })
  assert.equal(releaseParams({ genre: 'all' }, today).genre, '')
})
