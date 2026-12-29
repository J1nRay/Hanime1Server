/* 轻量运行时 i18n：简体中文（源语言）/ 繁体中文 / English。
 *
 * 页面与业务代码仍以简体中文书写，运行时通过 TreeWalker + MutationObserver
 * 对已渲染的文本节点与 placeholder / title / aria-label 属性做翻译，并在
 * 语言切换时依据保留的原文（WeakMap）重新翻译；Vue 更新文本后会自动识别
 * 为新的原文再次翻译。data-no-i18n 子树不翻译（如语言选择器自身）。
 * 确认弹窗与普通组件共用翻译。
 */

import { ref } from 'vue'
import { EN_DICT } from './en'
import { S2T_FROM, S2T_TO, TW_PHRASES, TW_PHRASES_GENERAL } from './zhTW'

export type Locale = 'zh-CN' | 'zh-TW' | 'en'

export const LOCALE_OPTIONS: Array<{ value: Locale; label: string }> = [
  { value: 'zh-CN', label: '简体中文' },
  { value: 'zh-TW', label: '繁體中文' },
  { value: 'en', label: 'English' },
]

const STORAGE_KEY = 'h1:locale'
const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/
const ATTRS = ['placeholder', 'title', 'aria-label']

function isLocale(value: unknown): value is Locale {
  return value === 'zh-CN' || value === 'zh-TW' || value === 'en'
}

function detectLocale(): Locale {
  if (typeof window === 'undefined') return 'zh-CN'
  const param = new URLSearchParams(window.location.search).get('lang')
  if (isLocale(param)) return param
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)
    if (isLocale(saved)) return saved
  } catch {
    /* localStorage 不可用时忽略 */
  }
  const nav = navigator.language || ''
  if (/^zh-(tw|hk|mo|hant)/i.test(nav)) return 'zh-TW'
  if (/^en/i.test(nav)) return 'en'
  return 'zh-CN'
}

export const locale = ref<Locale>('zh-CN')

/* ------------------------------- 繁简转换 ------------------------------- */
// 注意：词表中含扩展区汉字（UTF-16 代理对），必须按码点切分，不能按字符串下标取字符
const s2tFrom = Array.from(S2T_FROM)
const s2tTo = Array.from(S2T_TO)
const charMap = new Map<string, string>()
for (let i = 0; i < s2tFrom.length && i < s2tTo.length; i += 1) charMap.set(s2tFrom[i], s2tTo[i])

const twManualPhrases = [...TW_PHRASES].sort((a, b) => b[0].length - a[0].length)
const twGeneralMap = new Map(TW_PHRASES_GENERAL)

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

const twGeneralRe = TW_PHRASES_GENERAL.length
  ? new RegExp(
      [...TW_PHRASES_GENERAL].sort((a, b) => b[0].length - a[0].length).map(([key]) => escapeRegExp(key)).join('|'),
      'g',
    )
  : null

export function toTraditional(input: string): string {
  let text = input
  for (const [src, dst] of twManualPhrases) {
    if (text.includes(src)) text = text.split(src).join(dst)
  }
  if (twGeneralRe) {
    text = text.replace(twGeneralRe, (matched) => twGeneralMap.get(matched) || matched)
  }
  let out = ''
  for (const ch of text) {
    out += charMap.get(ch) || ch
  }
  // 逐字繁化会误伤部分保留原字的词（如「上游」→「上遊」），转换后做一次小范围修正
  for (const [wrong, right] of TW_POST_FIXES) {
    if (out.includes(wrong)) out = out.split(wrong).join(right)
  }
  return out
}

const TW_POST_FIXES: Array<[string, string]> = [
  ['上遊', '上游'],
  ['下遊', '下游'],
]

/* ------------------------------- 英文规则 ------------------------------- */
const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

function formatBigNumber(value: number): string {
  return Math.round(value).toLocaleString('en-US')
}

function translatePriority(label: string): string {
  if (label === '高') return 'High'
  if (label === '低') return 'Low'
  return 'Normal'
}

type RuleReplacer = string | ((...args: string[]) => string)
type Rule = [RegExp, RuleReplacer]

const EN_RULES: Rule[] = [
  [/^(\d+) 分钟以上$/, '$1 min+'],
  [/^(\d+) 分钟以内$/, 'Up to $1 min'],
  [/^隐藏已看完 \((\d+)\)$/, 'Hide watched ($1)'],
  [/^删除所选规则 \((\d+)\)$/, 'Delete selected rules ($1)'],
  [/^管理本机规则 \((\d+)\)$/, 'Manage local rules ($1)'],
  [/^移除所选字幕 \((\d+)\)$/, 'Remove selected subtitles ($1)'],
  [/^系列 · (.+)$/, 'Series · $1'],
  [/^视频 · (.+)$/, 'Video · $1'],
  /* ---- 时间与数字 ---- */
  [/^(\d+)\s*秒前$/, '$1s ago'],
  [/^(\d+)\s*分钟前$/, '$1 min ago'],
  [/^(\d+)\s*小时前$/, '$1 hr ago'],
  [/^(\d+)\s*天前$/, '$1d ago'],
  [/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}) · (刚刚|\d+ (?:分钟|小时|天)前)$/, (_m, date, rel) => `${date} · ${translateEnglish(rel)}`],
  [/^(\d+)\s*秒$/, '$1s'],
  [/^(\d*)% 已缓冲$/, '$1% buffered'],
  [/^(\d+)% 已播放$/, '$1% played'],
  [/^(\d+)\s*分钟$/, '$1 min'],
  [/^(\d+)\s*小时$/, '$1 hr'],
  [/^(\d+)\s*天$/, '$1d'],
  [/^(\d+)\s*分\s*(\d+)\s*秒$/, '$1m $2s'],
  [/^(\d+)\s*小时\s*(\d+)\s*分$/, '$1h $2m'],
  [/^(\d+)\s*天\s*(\d+)\s*小时$/, '$1d $2h'],
  [/^([\d.]+)亿$/, (_m, n) => formatBigNumber(Number(n) * 100_000_000)],
  [/^([\d.]+)万$/, (_m, n) => formatBigNumber(Number(n) * 10_000)],
  [/^([\d.]+)亿\s*次观看$/, (_m, n) => `${formatBigNumber(Number(n) * 100_000_000)} views`],
  [/^([\d.]+)万\s*次观看$/, (_m, n) => `${formatBigNumber(Number(n) * 10_000)} views`],
  [/^([\d,]+)\s*次观看$/, '$1 views'],
  [/^好评\s*([\d.]+%?)$/, '$1 positive'],
  [/^已选 (\d+)$/, '$1 selected'],
  [/^勾选播放或下载 (.+)$/, 'Select to play or download: $1'],
  [/^加入播放队列 (.+)$/, 'Queue $1'],
  [/^下载中 (\d+)%$/, 'Downloading $1%'],

  /* ---- 存储 / 耗时等组合文本 ---- */
  [/^下载目录 (\d+) 个文件 · 占用 (.+) · 磁盘剩余 (.+)$/, (_m, n, used, free) => `Downloads: ${n} files · ${used} used · ${free} free`],
  [/^（(\d+) 个文件 · (.+)）$/, (_m, n, size) => `(${n} files · ${size})`],
  [/^(\d+) 个文件 · (.+)$/, '$1 files · $2'],
  [/^（磁盘剩余 (.+) · 已用 (.+)%）$/, (_m, free, pct) => `(free ${free} · ${pct}% used)`],
  [/^· 服务器时间 (.+)$/, '· Server time $1'],
  [/^(\d+)\s*年$/, '$1'],
  [/^(\d+)\s*月$/, (_m, n) => MONTHS[Number(n) - 1] || `Month ${n}`],
  [/^(\d+)\s*年\s*(\d+)\s*月$/, (_m, y, n) => `${y} · ${MONTHS[Number(n) - 1] || n}`],
  [/^(\d+)\s*年\s*(\d+)\s*月新作$/, (_m, y, n) => `${y} · ${MONTHS[Number(n) - 1] || n} releases`],

  /* ---- 计数 ---- */
  [/^共 (\d+) 条观看记录$/, (_m, n) => `${n} history entries`],
  [/^共 (\d+) 个播放列表$/, (_m, n) => `${n} playlists`],
  [/^共 (\d+) 条历史记录$/, (_m, n) => `${n} history entries`],
  [/^(\d+) 部作品$/, '$1 videos'],
  [/^(\d+) 个任务$/, '$1 tasks'],
  [/^(\d+) 部$/, '$1 videos'],
  [/^(\d+) 个$/, '$1'],
  [/^\/ 共 (\d+) 页$/, '/ $1 pages'],
  [/^第 (\d+) 页$/, 'Page $1'],
  [/^已选 (\d+) 条$/, '$1 selected'],
  [/^全选当前 (\d+) 条$/, 'Select all $1'],
  [/^有 (\d+) 项修改尚未保存$/, (_m, n) => `${n} unsaved change${n === '1' ? '' : 's'}`],
  [/^该月共有 (\d+) 页结果，这里展示第 1 页。$/, (_m, n) => `That month has ${n} pages of results; showing page 1.`],
  [/^“(.+)” 的搜索结果$/, 'Results for "$1"'],
  [/^· 本页 (\d+) 部$/, '· $1 on this page'],
  [/^本页 (\d+) 部$/, '$1 on this page'],
  [/^已删除 (\d+) 条观看记录$/, (_m, n) => `Deleted ${n} history entries`],
  [/^确定删除选中的 (\d+) 条观看记录吗？$/, (_m, n) => `Delete ${n} selected history entries?`],

  /* ---- 播放与进度 ---- */
  [/^看到 (.+) \/ (.+)$/, 'Watched $1 / $2'],
  [/^已从 (.+) 继续播放$/, 'Resumed from $1'],
  [/^· 剩余 (.+)$/, '· $1 left'],
  [/^已自动跳过 (\d+) 部已看完作品$/, (_m, n) => `Auto-skipped ${n} watched ${Number(n) === 1 ? 'video' : 'videos'}`],
  [/^继续播放（第 (\d+) 部）$/, 'Continue (video $1)'],
  [/^已看 (\d+)%$/, 'Watched $1%'],
  [/^看到 (\d+:\d+(?::\d+)?)（(\d+)%）$/, 'Watched $1 ($2%)'],
  [/^从当前进度（(\d+:\d+(?::\d+)?)）$/, 'Current position ($1)'],
  [/^签名有效期至 (\d{2}:\d{2})（默认 6 小时）$/, 'Signature valid until $1 (default 6h)'],
  [/^· 总时长约 (.+)$/, '· ~$1 total'],
  [/^· 更新于 (.+)$/, '· Updated $1'],
  [/^更新于 (.+)$/, 'Updated $1'],
  [/^(\d+) 秒后自动播放$/, (_m, n) => `Playing in ${n}s`],

  /* ---- 标题与设置摘要 ---- */
  [/^(.+) v([\d.]+) · 已运行 (.+) · 抓取模式 (.+)$/, (_m, name, ver, up, mode) => `${name} v${ver} · Uptime ${translateEnglish(up)} · Fetch mode ${translateEnglish(mode)}`],
  [/^(.+) · Hanime1Server$/, (_m, title) => `${translateEnglish(title)} · Hanime1Server`],
  [/^选择：(.+)$/, 'Select: $1'],

  /* ---- 限速状态 ---- */
  [/^当前限速 (\d+) KB\/s$/, 'Limit $1 KB/s'],
  [/^当前限速 (\d+) KB\/s（时段 (.+)）$/, 'Limit $1 KB/s ($2)'],
  [/^当前不限速（时段 (.+)）$/, 'No limit ($1)'],
  [/^命中时段 (.+)，当前限速 (\d+) KB\/s$/, (_m, w, n) => `Window $1 · limit $2 KB/s`],
  [/^命中时段 (.+)，不限速$/, 'Window $1 · unlimited'],
  [/^未命中时段，当前限速 (\d+) KB\/s$/, 'No active window · limit $1 KB/s'],
  [/^未命中时段，当前不限速$/, 'No active window · unlimited'],
  [/^服务器时间 (.+)$/, 'Server time $1'],

  /* ---- 提示消息（前端 toast / 弹窗 / 后端消息） ---- */
  [/^下载完成：(.+)$/, 'Download complete: $1'],
  [/^下载失败：(.+)$/, 'Download failed: $1'],
  [/^已加入下载队列：(\d+) 个任务（(.+)）$/, (_m, n, q) => `Queued ${n} tasks (${q})`],
  [/^已加入下载队列（(.+)）$/, 'Added to download queue ($1)'],
  [/^「(.+)」播放失败，已自动切换至 (.+)$/, 'Playback of "$1" failed; switched to $2 automatically'],
  [/^已创建播放列表「(.+)」$/, 'Created playlist "$1"'],
  [/^已加入播放列表「(.+)」$/, 'Added to playlist "$1"'],
  [/^已新建「(.+)」并加入当前作品$/, 'Created "$1" and added this video'],
  [/^已更新队列顺序（(\d+) 个任务）$/, (_m, n) => `Queue order updated (${n} tasks)`],
  [/^已暂停 (\d+) 个任务$/, (_m, n) => `Paused ${n} tasks`],
  [/^已继续 (\d+) 个任务$/, (_m, n) => `Resumed ${n} tasks`],
  [/^已清理 (\d+) 个已完成任务及本地文件$/, (_m, n) => `Cleared ${n} completed tasks and local files`],
  [/^已清理 (\d+) 项缓存$/, (_m, n) => `Cleared ${n} cache items`],
  [/^优先级已调整为「(.+)」$/, (_m, label) => `Priority set to ${translatePriority(label)}`],
  [/^切换到第 (\d+) 张推荐$/, 'Go to slide $1'],
  [/^移除：(.+)$/, 'Remove: $1'],
  [/^查看 (\d+) 条回复$/, (_m, n) => `View ${n} replies`],
  [/^(\d+) 个分段并行下载$/, '$1 parallel segments'],

  /* ---- 限速时段校验 ---- */
  [/^第 (\d+) 条时段的开始与结束时间不能相同$/, 'Window $1: start and end cannot be the same'],
  [/^第 (\d+) 条时段未填写完整$/, 'Window $1 is incomplete'],
  [/^第 (\d+) 条时段的限速值无效$/, 'Window $1 has an invalid speed limit'],
  [/^限速时段「(.+)」与「(.+)」时间重叠$/, 'Windows $1 and $2 overlap'],

  /* ---- 通知 / 收尾动作 ---- */
  [/^· (\d+) 秒后自动(关机|休眠)$/, (_m, n, kind) => `· ${kind === '关机' ? `Shutting down in ${n}s` : `Sleeping in ${n}s`}`],
  [/^(\d+) 秒后自动(关机|休眠)$/, (_m, n, kind) => (kind === '关机' ? `Shutting down in ${n}s` : `Sleeping in ${n}s`)],
  [/^取消自动(关机|休眠)$/, (_m, kind) => (kind === '关机' ? 'Cancel auto shutdown' : 'Cancel auto sleep')],
  [/^已取消自动(关机|休眠)$/, (_m, kind) => (kind === '关机' ? 'Cancelled auto shutdown' : 'Cancelled auto sleep')],
  [/^共 (\d+) 个下载任务已全部完成$/, (_m, n) => `All ${n} download tasks finished`],
  [/^测试通知已发送（(.+)）$/, 'Test notification sent ($1)'],
  [/^测试通知发送失败：(.+)$/, 'Test notification failed: $1'],
  [
    /^确定启用「全部下载完成后自动(关机|休眠)」吗？\n倒计时期间可在任意页面顶部横幅取消；倒计时结束时会立即调用系统(关机|休眠)命令。$/,
    (_m, kind) => {
      const action = kind === '关机' ? 'shutdown' : 'sleep'
      return `Enable "auto ${action} after all downloads finish"?\nYou can cancel from the top banner on any page during the countdown; when it ends, the system ${action} command runs immediately.`
    },
  ],

  /* ---- 确认弹窗 ---- */
  [/^确定删除任务「(.+)」吗？\n已下载的本地文件也会一并删除。$/, 'Delete task "$1"?\nDownloaded local files will also be deleted.'],
  [/^确定删除任务「(.+)」吗？\n已下载的临时文件会被清理。$/, 'Delete task "$1"?\nTemporary files will be cleaned up.'],
  [/^确定清理全部 (\d+) 个已完成任务及其本地文件吗？此操作不可恢复。$/, (_m, n) => `Clear all ${n} completed tasks and their local files? This cannot be undone.`],
  [/^确定删除播放列表「(.+)」吗？\n仅删除合集关系，不会删除视频或已下载的文件。$/, 'Delete playlist "$1"?\nOnly the collection is removed; videos and downloaded files are kept.'],
  [/^确定清空全部 (\d+) 条观看历史吗？此操作不可撤销。$/, (_m, n) => `Clear all ${n} history entries? This cannot be undone.`],

  /* ---- 备份与迁移 ---- */
  [/^已读取备份：(.+)$/, 'Backup loaded: $1'],
  [/^不支持的备份版本：(.+)$/, 'Unsupported backup version: $1'],
  [
    /^备份内容：收藏 (\d+) 条 · 稍后观看 (\d+) 条 · 观看历史 (\d+) 条 · 播放列表 (\d+) 个（(\d+) 部作品）$/,
    (_m, f, w, h, p, items) => `Backup contents: ${f} favorites · ${w} watch later · ${h} history · ${p} playlists (${items} items)`,
  ],
  [
    /^收藏 (\d+) 条、稍后观看 (\d+) 条、观看历史 (\d+) 条、播放列表 (\d+) 个（共 (\d+) 部作品）$/,
    (_m, f, w, h, p, items) => `${f} favorites, ${w} watch later, ${h} history, ${p} playlists (${items} items)`,
  ],
  [
    /^确定以覆盖方式导入备份吗？\n将先清空当前收藏、稍后观看、观看历史与播放列表，再写入备份内容：(.+)。此操作不可撤销。$/,
    (_m, summary) =>
      `Import backup in replace mode?\nCurrent favorites, watch later, history and playlists are cleared first, then the backup is written: ${translateEnglish(summary)}. This cannot be undone.`,
  ],
  [
    /^确定以合并方式导入备份吗？\n将只补充当前不存在的条目（已有记录保持不变）：(.+)。$/,
    (_m, summary) =>
      `Import backup in merge mode?\nOnly entries missing locally are added (existing records stay unchanged): ${translateEnglish(summary)}.`,
  ],
  [
    /^(合并|覆盖)导入完成：收藏 (\d+) 条、稍后观看 (\d+) 条、观看历史 (\d+) 条、播放列表 (\d+) 个（共 (\d+) 部作品）(?:，跳过 (\d+) 项（已存在或无效）)?(；已同时应用备份中的设置)?$/,
    (_m, mode, f, w, h, p, items, skipped, applied) => {
      let text = `${mode === '覆盖' ? 'Replace' : 'Merge'} import done: ${f} favorites, ${w} watch later, ${h} history, ${p} playlists (${items} items)`
      if (skipped) text += `; skipped ${skipped} (existing or invalid)`
      if (applied) text += '; settings from the backup applied'
      return text
    },
  ],

  /* ---- 数据体检与清理 ---- */
  [/^发现 (\d+) 项需要处理$/, (_m, n) => `${n} ${n === '1' ? 'issue' : 'issues'} need attention`],
  [/^可释放约 (.+)$/, 'Reclaimable ~$1'],
  [/^· 上次清理 (.+)$/, (_m, rest) => `· Last cleanup ${translateEnglish(rest)}`],
  [/^(\d+) 条$/, '$1'],
  [/^(\d+) 个 · (.+)$/, '$1 · $2'],
  [/^例：(.+)$/, (_m, names) => `e.g. ${names.replace(/、/g, ', ')}`],
  [/^清理未关联文件（(.+)）$/, 'Remove untracked files ($1)'],
  [
    /^确定删除下载目录中 (\d+) 个未关联文件吗（共 (.+)）？\n这些文件不被任何下载任务引用，可能包含你手动放入的视频，删除后不可恢复。$/,
    (_m, n, size) =>
      `Delete ${n} untracked files (${size} total) from the download directory?\nThey are not referenced by any download task and may include videos you placed manually. This cannot be undone.`,
  ],
  [/^下载目录 (\d+) 个文件 · (.+)$/, 'Downloads: $1 files · $2'],
  [/^· 图片缓存 (\d+) 个 · (.+)$/, '· Image cache: $1 files · $2'],
  [/^· 数据库 (.+)$/, '· Database: $1'],
  [
    /^清理完成：失效下载记录 (\d+) 条、临时文件 (\d+) 个、未关联文件 (\d+) 个、未引用图片缓存 (\d+) 个、孤儿合集条目 (\d+) 条、损坏记录 (\d+) 条，释放 (.+)$/,
    (_m, missing, temp, orphan, unused, playlist, broken, freed) => {
      const count = (value: string, one: string, many: string) => `${value} ${Number(value) === 1 ? one : many}`
      return `Cleanup done: ${count(missing, 'stale record', 'stale records')}, ${count(temp, 'temp file', 'temp files')}, ${count(orphan, 'untracked file', 'untracked files')}, ${count(unused, 'unused image', 'unused images')}, ${count(playlist, 'orphan playlist item', 'orphan playlist items')}, ${count(broken, 'broken record', 'broken records')}; freed ${freed}`
    },
  ],

  /* ---- 定时计划任务 ---- */
  [/^每天 (\d{2}:\d{2})$/, 'Daily at $1'],
  [
    /^(.+) · (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) · (刚刚|\d+ (?:分钟|小时|天)前)$/,
    (_m, head, date, rel) => `${head} · ${date} · ${translateEnglish(rel)}`,
  ],
  [/^每 (\d+) 小时$/, (_m, n) => `Every ${n} ${n === '1' ? 'hour' : 'hours'}`],
  [/^每 (\d+) 分钟$/, 'Every $1 min'],
  [
    /^保留 (\d+) 份 · (含设置|不含设置)$/,
    (_m, n, mode) => `Keep ${n} · ${mode === '含设置' ? 'with settings' : 'without settings'}`,
  ],
  [/^下次运行：(.+)$/, 'Next run: $1'],
  [/^· 上次运行 (.+)$/, (_m, rest) => `· Last run ${translateEnglish(rest)}`],
  [/^已归档 (\d+) 份 · (.+)$/, '$1 archived · $2'],
  [
    /^已生成备份 (.+?)（收藏 (\d+) 条、稍后观看 (\d+) 条、观看历史 (\d+) 条、播放列表 (\d+) 个），保留最近 (\d+) 份(?:，清理旧备份 (\d+) 份)?$/,
    (_m, name, f, w, h, p, keep, removed) =>
      `Backup created: ${name} (${f} favorites, ${w} watch later, ${h} history, ${p} playlists); keeping last ${keep}${removed ? `; removed ${removed} old ${Number(removed) === 1 ? 'backup' : 'backups'}` : ''}`,
  ],
  [/^已清理 (\d+) 项缓存（内存 (\d+) 项、图片 (\d+) 个）$/, 'Cleared $1 cache items (memory: $2, images: $3)'],
  [/^执行失败：(.+?)(（已发送失败告警）)?$/, (_m, err, alerted) => `Run failed: ${err}${alerted ? ' (failure alert sent)' : ''}`],
  [/^已创建计划任务「(.+)」$/, 'Scheduled task "$1" created'],
  [/^已启用「(.+)」$/, 'Enabled "$1"'],
  [/^已暂停「(.+)」$/, 'Paused "$1"'],
  [
    /^确定删除计划任务「(.+)」吗？\n已生成的备份归档不会被删除。$/,
    (_m, name) => `Delete scheduled task "${name}"?\nGenerated backup archives will be kept.`,
  ],
  [
    /^确定删除备份归档「(.+)」吗？此操作不可恢复。$/,
    (_m, name) => `Delete backup archive "${name}"?\nThis cannot be undone.`,
  ],
  /* ---- 任务执行历史与失败告警 ---- */
  [/^共 (\d+) 次 · 成功 (\d+) · 失败 (\d+)$/, (_m, total, ok, bad) => `${total} ${Number(total) === 1 ? 'run' : 'runs'} · ${ok} succeeded · ${bad} failed`],
  [/^耗时 (.+)$/, 'Duration $1'],
  [/^告警未发送：(.+)$/, (_m, detail) => `Alert not sent: ${translateEnglish(detail)}`],
  [/^Webhook 未启用$/, 'Webhook disabled'],
  [/^未订阅该事件$/, 'Event not subscribed'],
  [/^未配置 Webhook 地址$/, 'Webhook URL not set'],
  [/^未配置通知服务$/, 'Notifier unavailable'],
  [/^Webhook 返回 HTTP (\d+)$/, 'Webhook returned HTTP $1'],
  [/^Webhook 请求失败：(.+)$/, 'Webhook request failed: $1'],
  [/^告警发送异常：(.+)$/, 'Alert error: $1'],
  [/^已清空 (\d+) 条执行历史$/, (_m, n) => `Cleared ${n} run history ${Number(n) === 1 ? 'entry' : 'entries'}`],
  [/^加载更多（已显示 (\d+) \/ (\d+)）$/, 'Load more (showing $1 / $2)'],
  [
    /^确定清空全部 (\d+) 条计划任务执行历史吗？\n(?:其中包含 (\d+) 条失败记录。\n)?计划任务本身与已生成的备份归档不受影响，此操作不可撤销。$/,
    (_m, total, failed) =>
      `Clear all ${total} scheduled task run history entries?${failed ? `\nIncludes ${failed} failed ${Number(failed) === 1 ? 'record' : 'records'}.` : ''}\nScheduled tasks and generated backup archives are not affected. This cannot be undone.`,
  ],
  /* ---- 播放器进阶：字幕、跳过与快捷键 ---- */
  [/^(SRT|VTT|ASS) · (\d+) 条$/, (_m, fmt, n) => `${fmt} · ${n} ${Number(n) === 1 ? 'cue' : 'cues'}`],
  [/^字幕：(.+)（(\d+)\/(\d+)）$/, (_m, name, i, total) => `Subtitle: ${name} (${i}/${total})`],
  [/^([^\n：]{1,160}\.(?:srt|vtt|ass|ssa|txt))：(.+)$/i, (_m, head, tail) => `${head}: ${translateEnglish(tail)}`],
  [/^已加载 (\d+) 个字幕$/, (_m, n) => `Loaded ${n} subtitle${Number(n) === 1 ? '' : 's'}`],
  [/^已加载字幕：(.+)$/, 'Loaded subtitle: $1'],
  [/^字幕链接加载失败（跨域受限时请下载后用本地文件加载）：(.+)$/, 'Subtitle URL failed to load (download it and load locally if CORS is restricted): $1'],
  [/^片头 (\d+)s（(自动|手动)）$/, (_m, n, mode) => `intro ${n}s (${mode === '自动' ? 'auto' : 'manual'})`],
  [/^片尾提前 (\d+)s（(自动|手动)）$/, (_m, n, mode) => `outro ${n}s early (${mode === '自动' ? 'auto' : 'manual'})`],
  [/^((?:本片自定义|继承自本系列))：(.*)$/, (_m, scope, rest) => `${translateEnglish(scope)}: ${rest.split('，').map((part) => translateEnglish(part)).join(', ')}`],
  [/^跳过规则已保存（(本片|本系列)）$/, (_m, scope) => `Skip rule saved (${scope === '本片' ? 'this video' : 'this series'})`],
  [/^已清除(本片|本系列)跳过规则$/, (_m, scope) => `Cleared skip rule for ${scope === '本片' ? 'this video' : 'this series'}`],
  [/^片头结束位置已设为 (.+)，点「保存规则」生效$/, 'Intro end set to $1 (click Save rule to apply)'],
  [/^片尾提前量已设为 (\d+) 秒，点「保存规则」生效$/, 'Outro lead set to $1s (click Save rule to apply)'],
  [/^已跳过片头 → (.+)$/, 'Skipped intro → $1'],
  [/^已自动跳过片头 → (.+)$/, 'Auto-skipped intro → $1'],
  [/^倍速 ([\d.]+)x$/, 'Speed $1x'],
  [/^音量 (\d+)%$/, 'Volume $1%'],
  [/^快进 (\d+) 秒$/, 'Forward $1s'],
  [/^快退 (\d+) 秒$/, 'Back $1s'],
  [/^跳转到 (\d+)%$/, 'Jumped to $1%'],
  [/^移除字幕 (.+)$/, 'Remove subtitle $1'],
  [/^字幕颜色 (.+)$/, (_m, label) => `Subtitle color: ${translateEnglish(label)}`],
  [/^保存到系列：(.+)$/, 'Save to series: $1'],
  [/^系列名：(.+)；本片单独设置的规则优先于系列规则$/, 'Series: $1 (a video-specific rule overrides the series rule)'],
  [/^提前 (\d+)s$/, '$1s early'],
]

function translateEnglish(core: string): string {
  const exact = EN_DICT[core]
  if (exact !== undefined) return exact
  for (const [pattern, replacer] of EN_RULES) {
    if (!pattern.test(core)) continue
    if (typeof replacer === 'function') {
      return core.replace(pattern, replacer as unknown as (substring: string, ...args: any[]) => string)
    }
    return core.replace(pattern, replacer)
  }
  return core
}

/** 翻译一段文本（保留首尾空白；无中文时原样返回）。 */
export function translate(raw: string, target: Locale = locale.value): string {
  if (target === 'zh-CN' || !raw) return raw
  const match = /^(\s*)([\s\S]*?)(\s*)$/.exec(raw)
  if (!match) return raw
  const [, lead, core, trail] = match
  if (!core || !CJK_RE.test(core)) return raw
  const translated = target === 'zh-TW' ? toTraditional(core) : translateEnglish(core)
  return translated === core ? raw : `${lead}${translated}${trail}`
}

/* ------------------------------- DOM 翻译 ------------------------------- */
const originalText = new WeakMap<Text, string>()
const appliedText = new WeakMap<Text, string>()
const originalAttrs = new WeakMap<Element, Map<string, { src: string; applied: string }>>()
const trackedTexts = new Set<Text>()
const trackedElements = new Set<Element>()

let observer: MutationObserver | null = null
let initialized = false

function isSkipped(node: Node): boolean {
  let el: Element | null = node.nodeType === Node.TEXT_NODE ? node.parentElement : (node as Element)
  while (el) {
    if (el.hasAttribute && el.hasAttribute('data-no-i18n')) return true
    const tag = el.tagName
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT' || tag === 'PRE' || tag === 'TEXTAREA') return true
    el = el.parentElement
  }
  return false
}

function translateTextNode(node: Text, mode: 'auto' | 'force' = 'auto'): void {
  if (!node.isConnected || isSkipped(node)) return
  const current = node.nodeValue ?? ''
  let source: string
  if (mode === 'force') {
    source = originalText.get(node) ?? current
    originalText.set(node, source)
  } else {
    const stored = originalText.get(node)
    if (stored === undefined) {
      source = current
      originalText.set(node, source)
    } else if (current === appliedText.get(node)) {
      return // 我们自己写入的译文，忽略
    } else {
      source = current // Vue 更新了文本：作为新的原文
      originalText.set(node, source)
    }
  }
  const next = translate(source)
  if (next !== current) node.nodeValue = next
  appliedText.set(node, next)
  trackedTexts.add(node)
}

function translateAttr(el: Element, attr: string, mode: 'auto' | 'force' = 'auto'): void {
  if (isSkipped(el)) return
  const current = el.getAttribute(attr)
  if (current === null) return
  let store = originalAttrs.get(el)
  if (!store) {
    store = new Map()
    originalAttrs.set(el, store)
  }
  const entry = store.get(attr)
  let source: string
  if (mode === 'force') {
    source = entry?.src ?? current
  } else if (!entry) {
    source = current
  } else if (current === entry.applied) {
    return
  } else {
    source = current
  }
  const next = translate(source)
  store.set(attr, { src: source, applied: next })
  if (next !== current) el.setAttribute(attr, next)
  trackedElements.add(el)
}

function translateTree(root: Node, mode: 'auto' | 'force' = 'auto'): void {
  if (root.nodeType === Node.TEXT_NODE) {
    translateTextNode(root as Text, mode)
    return
  }
  if (root.nodeType === Node.ELEMENT_NODE) {
    if (isSkipped(root)) return
    const el = root as Element
    for (const attr of ATTRS) {
      if (el.hasAttribute(attr)) translateAttr(el, attr, mode)
    }
    el.querySelectorAll('[placeholder],[title],[aria-label]').forEach((child) => {
      for (const attr of ATTRS) {
        if (child.hasAttribute(attr)) translateAttr(child, attr, mode)
      }
    })
  }
  if (root.nodeType !== Node.ELEMENT_NODE && root.nodeType !== Node.DOCUMENT_NODE && root.nodeType !== Node.DOCUMENT_FRAGMENT_NODE) {
    return
  }
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  let node = walker.nextNode()
  while (node) {
    translateTextNode(node as Text, mode)
    node = walker.nextNode()
  }
}

function handleMutations(mutations: MutationRecord[]): void {
  for (const mutation of mutations) {
    if (mutation.type === 'characterData') {
      if (mutation.target.nodeType === Node.TEXT_NODE) translateTextNode(mutation.target as Text)
    } else if (mutation.type === 'childList') {
      mutation.addedNodes.forEach((node) => {
        if (node.nodeType === Node.TEXT_NODE) translateTextNode(node as Text)
        else if (node.nodeType === Node.ELEMENT_NODE) translateTree(node)
      })
    } else if (mutation.type === 'attributes' && mutation.attributeName && ATTRS.includes(mutation.attributeName)) {
      if (mutation.target.nodeType === Node.ELEMENT_NODE) {
        translateAttr(mutation.target as Element, mutation.attributeName)
      }
    }
  }
}

export function applyLocale(target: Locale): void {
  locale.value = target
  if (typeof document === 'undefined') return
  document.documentElement.lang = target === 'zh-TW' ? 'zh-TW' : target === 'en' ? 'en' : 'zh-CN'
  if (!initialized) return
  for (const node of Array.from(trackedTexts)) if (!node.isConnected) trackedTexts.delete(node)
  for (const el of Array.from(trackedElements)) if (!el.isConnected) trackedElements.delete(el)
  const title = document.querySelector('title')
  if (title) translateTree(title, 'force')
  if (document.body) translateTree(document.body, 'force')
}

export function setLocale(target: Locale): void {
  if (!isLocale(target)) return
  try {
    window.localStorage.setItem(STORAGE_KEY, target)
  } catch {
    /* ignore */
  }
  applyLocale(target)
}

export function initI18n(): void {
  if (initialized || typeof window === 'undefined' || typeof document === 'undefined') return
  const detected = detectLocale()
  try {
    const param = new URLSearchParams(window.location.search).get('lang')
    if (isLocale(param)) window.localStorage.setItem(STORAGE_KEY, param)
  } catch {
    /* ignore */
  }
  initialized = true
  observer = new MutationObserver(handleMutations)
  observer.observe(document.documentElement, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ATTRS,
  })
  applyLocale(detected)
}

/** 仅用于测试/调试：主动重新应用当前语言。 */
export function refreshI18n(): void {
  applyLocale(locale.value)
}
