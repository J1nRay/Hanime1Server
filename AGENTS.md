# Hanime1Server 智能体开发规范

本文件适用于整个仓库。开始时先读用户当前要求，运行 `git status --short`，再沿调用链查看相关代码、测试和样例。保留工作区中与任务无关的修改。部署与功能说明见 [README](README.md)，本轮问题及复测记录见 [代码审阅报告](docs/code-review.md)。

## 从哪里开始

| 要改的行为 | 首先阅读 | 需要一起核对 |
| --- | --- | --- |
| 服务启动、停机、端口 | `backend/main.py`、`backend/app/main.py`、`backend/app/container.py` | `scripts/`、`Dockerfile`、`docker-compose.yml`、健康检查 |
| API 与数据结构 | `backend/app/api/router.py`、`backend/app/api/endpoints/`、`backend/app/schemas/` | `frontend/src/api/`、`frontend/src/types/index.ts`、对应 store 和页面 |
| 首页、搜索、详情、评论 | `backend/app/scraper/`、`backend/app/services/video_service.py` | `backend/app/core/cache.py`、`backend/tests/fixtures/`、`backend/tools/mock_upstream.py` |
| 下载与进度 | `backend/app/services/download_service.py`、`backend/app/schemas/download.py` | `frontend/src/stores/downloads.ts`、`DownloadsView.vue`、下载目录体检、完成通知 |
| 手机遥控 | `backend/app/api/endpoints/remote.py`、`frontend/src/utils/remote.ts` | `RemotePair.vue`、`RemoteView.vue`、`VideoView.vue`、`main.ts`、Vite 代理、`test_remote.py` |
| 顶栏与设置导航 | `AppHeader.vue`、`HeaderMenu.vue`、`stores/channels.ts`、`SettingsView.vue` | 首页图钉和「查看全部」共用查询参数。新增设置同步登记分类、关键词、可见条件和 editable 分组，验证切换时保留草稿。确认操作使用 `ConfirmDialog.vue`，保留取消与风险提示。 |
| 新番速览 | `ReleasesView.vue`、`PageNav.vue`、`siteQuery.ts` | 月份与类型切换重置页码。保留上游原始类型值，站内 all 仅用于表示全部类型。分页组件与搜索页共用。新番和分类页共用 `CoverShowcase.vue`，轮播只使用本页可见作品，保留悬停、键盘暂停与减少动态效果支持。 |
| 搜索和稍后观看连播 | `SearchView.vue`、`LibraryView.vue`、`VideoView.vue` | `library_service.py`、资料库模型、`autoplay.ts`、`playbackRules.ts`、`frontend/tests/playback.test.mjs` |
| 播放与外部播放器 | `backend/app/services/media_service.py`、`backend/app/core/auth.py` | `frontend/src/components/VideoPlayer.vue`、`ExternalPlayerButton.vue`、`frontend/src/views/VideoView.vue` |
| 资料库、备份、计划任务 | `backend/app/db/database.py`、`backend/app/services/` 中对应服务 | `backend/app/schemas/`、`frontend/src/views/`、设置与导入导出 |
| 配置、通知和电源动作 | `backend/app/config.py`、`backend/app/api/endpoints/settings_api.py` | `.env.example`、Compose、备份允许的字段、`SettingsView.vue`、`core/power.py` |

## 改动原则

- 先确认可复现的触发条件和预期结果。修复缺陷时补一个能在旧实现上失败的测试。性能变更记录相同输入下的查询次数、耗时或资源占用。
- 路由负责输入、鉴权和响应，服务负责业务规则。共用依赖由 `container.py` 组装，长生命周期资源在 `lifespan` 中登记释放。避免在异步请求内直接做大范围磁盘扫描。
- 必要时可以重写模块或调整内部接口。同步修改请求端、响应模型、调用方、测试、模拟数据和文档。保留已有功能及用户数据，说明旧客户端需要的适配。检查旧标签页向新服务提交请求时的行为。
- Vue 组件用 TypeScript 和组合式 API。跨页面状态放在 Pinia，复用现有请求、错误提示、图标和样式。异步结果写回前核对会话或页面是否已变化。新文案检查简体、繁体、英文以及键盘和窄屏操作。
- 源码使用 UTF-8。不要手改 `frontend/dist/`、虚拟环境或依赖目录。引入依赖时同步维护对应的清单和锁文件。

## 不能破坏的行为

1. **持久化。** SQLite 使用一条应用级连接。多步写入用 `async with db.transaction():`。同一任务可以嵌套，其他任务要等待。事务内不要等待另一个也需要数据库的任务。表结构改动同时覆盖新库、旧库迁移和重复启动。
2. **下载。** 分段文件按目标长度预分配。以实际写入进度和合法的字节范围判断完成。测试中途停机、分段数变化、暂停保留、恢复顺序、异常响应和最终文件内容。清理前复核任务引用，未关联文件需用户明确选择清理。
3. **实时状态。** HTTP 和 WebSocket 共用下载模型。核对首次快照、增量、掉线轮询、重连和退出登录。过期的 HTTP 响应不能覆盖较新的推送或重新填入已退出会话。
4. **外部集成。** 保持 `/api/system/health`、Webhook 事件、外部播放器签名的资源范围和有效期。在线流与本地文件都要验证 HEAD 和 Range。PWA 不缓存 API、鉴权数据和媒体流。
5. **运行方式。** 当前下载队列与调度锁属于单进程。不要对同一数据目录启动多个工作进程。修改调度逻辑时检查手动运行、改期、停用、重启补跑与执行记录。
6. **遥控。** 桌面角色沿用访问保护，手机只能通过一次性凭据控制该播放器。保持同源检查，凭据仅在 URL 片段和 WebSocket 帧内交换，勿写入日志或本地存储。两端同步更新命令白名单、值域和视频 ID 检查。用两个独立浏览器上下文验证扫码、滑动、双向同步、切集保留连接、断线重连和主动断开。离开详情页或退出登录后必须释放会话。
7. **队列。** 临时选播快照由 `stores/downloads.ts` 保存，切集保留队列标识和本地来源，不能把失效队列回退到未选择的作品。全屏目标为详情页稳定的 `.video-stage`，切集不可卸载该节点。验证 Windows 普通和最大化窗口的全屏与还原。稍后观看列表接口返回观看进度，单条添加接口仅返回快照。新增队列来源复用现有的选集和进度函数。核对自动切集后媒体确实开始播放、浏览器拒绝自动播放时有提示，以及字幕和跳过规则的作用域。
8. **搜索。** 区分显示名与原站表单值。旧链接的标签仅在显示名唯一匹配时转换，保留原站值和未知值，关键词不做转换。路由解析统一走 `siteQuery.ts`，请求上游使用重复 `tags[]`，时长中的加号必须编码为 `%2B`。顶栏搜索清空栏目与筛选条件，栏目内搜索保留条件。新增筛选同步检查路由、接口、缓存键和请求参数。用 `frontend/tests/search.test.mjs`、`test_api.py` 和 `test_parsing.py` 验证查询往返、空结果与解析异常。
9. **下载目录。** 新任务将目录写入 downloads.download_root。切换目录不得搬动旧任务文件，恢复、播放、清理与打开目录均应按任务根路径解析。路径选择、更新和打开文件夹只允许同源本机操作。选择器只返回草稿路径，取消或超时不得改动配置。备份导入不可修改下载目录。验证时替换文件管理器调用并使用临时空目录。

## 构建与验证

以下 PowerShell 命令从仓库根目录执行。项目声明 Python 3.10+、Node.js 18+，本轮验证使用 Python 3.13 和 Node.js 22。新环境先按 README 创建 `backend/.venv`，安装 `backend/requirements-dev.txt`，在 `frontend/` 执行 `npm.cmd ci`。

```powershell
Push-Location backend
$env:POWER_ACTION_DRY_RUN = 'true'
.\.venv\Scripts\python.exe -m pytest -q
Pop-Location

Push-Location frontend
npm.cmd test
npm.cmd run build
Pop-Location

git diff --check
```

- 后端可在 `backend/` 先执行 `.\.venv\Scripts\python.exe -m pytest -q tests/test_download.py` 等相关文件。前端 `npm.cmd test` 使用 Node 测试运行器与 Vite，`npm.cmd run build` 包含类型检查。构建后重启后端以使用新静态资源。
- 接口回归优先用本地夹具和模拟服务。手工联调在独立终端运行 `backend/tools/mock_upstream.py`，按 README 的离线演示设置本机地址。系统代理存在时设置 `NO_PROXY=127.0.0.1,localhost,::1`。禁用真实 Webhook，电源动作使用模拟执行器。
- 指定临时 `DATA_DIR` 和 `DOWNLOAD_DIR` 仍会沿用原配置文件。涉及设置写入时，用测试夹具把 `settings.env_file` 指向临时路径，或在隔离副本运行。勿将密码、签名地址、用户数据库、下载文件或真实通知地址写入仓库或报告。
- 上线前若涉及数据变更，停服后保存数据库一致性快照、配置和对应下载文件。在副本上验证升级和恢复。JSON 资料库备份不含下载任务、视频文件或完整调度状态。
- 交付时列出已修复的问题、验证命令和结果、未验证项及升级影响。目录、命令或关键约定变化时同步更新本文件。


## 互动手册

`website/` 是独立的 GitHub Pages 静态站，导览正文来自 README 中的 `<!-- tour -->` 区段。使用 Node.js 22，在仓库根目录执行 `npm.cmd --prefix website ci` 和 `npm.cmd --prefix website test`，测试会构建网站并用本机 Chrome 检查文档互动、选座和导览。网站不连接应用服务，不要将真实观看数据或配置复制到构建产物。

## 安装包与版本更新

- 客户端检查更新的入口为 `frontend/src/stores/updates.ts`、`App.vue` 与设置页 `#install`，验收用例在 `frontend/tests/updates.test.mjs`。更新源与正式仓库名称必须一致。手动请求不受自动开关限制，后台检查失败不得中断主界面。
- 两个平台共享 `backend/embedded.py`。Android 升级须验证旧连接仍在 TIME_WAIT 时能继续启动，保留端口 17802 和已有数据。Windows 使用独立数据目录，Android 将前端与 Python 代码放入 APK。不要把源码版数据复制进构建上下文。
- 发版前阅读 [发布手册](docs/releasing.md)，核对版本号、签名身份、文件摘要及 GitHub 发布目标。仓库内不存放安装包、私钥、密码和本机 SDK 配置。
