<a href="https://j1nray.github.io/Hanime1Server/"><img src="website/assets/cover.svg" alt="进入像素电影院 · Hanime1Server 互动手册" width="100%"></a>

# Hanime1Server

自托管的视频浏览、播放与下载应用。Windows 和 Android 安装包均内置本地服务，也支持用 Python 或 Docker 部署。

[下载最新正式版](https://github.com/J1nRay/Hanime1Server/releases/latest) · [安装说明](#下载与安装) · [网络代理](#网络代理) · [界面预览](#界面预览) · [更新记录](CHANGELOG.md) · [构建安装包](docs/releasing.md)

> [!IMPORTANT]
> **网络要求**　如果当前网络无法直连上游站点，需要科学上网，或在 **系统设置 → 网络代理** 中开启「抓取与播放代理」，填写可用的代理地址并点击「保存并生效」。
> 下载使用独立的代理设置。首页加载失败、搜索超时或出现 HTTP 502 时，请先查看[代理配置图解](#网络代理)。

<p align="center"><strong><a href="https://j1nray.github.io/Hanime1Server/">像素电影院</a>　·　今晚放映《海岸线末班车》</strong><br><sub>选一个座位，点票面领取纪念票。进场后可以逛大厅、放映厅、放映室和天台。　<a href="#user-content-seat-0">重新选座</a></sub></p>

<pre><span id="user-content-seat-0">&emsp;<a href="#user-content-seat-1"><img width="33.33%" align="top" alt="选择 A03" src="website/assets/chair-A03.svg"></a><a href="#user-content-seat-2"><img width="33.33%" align="top" alt="选择 B05" src="website/assets/chair-B05.svg"></a><a href="#user-content-seat-3"><img width="33.33%" align="top" alt="选择 C07" src="website/assets/chair-C07.svg"></a>&emsp;</span> <span id="user-content-seat-1">&emsp;<a href="https://j1nray.github.io/Hanime1Server/#seat-A03"><img width="100%" align="top" alt="领取 A03 纪念票" src="website/assets/ticket-A03.svg"></a>&emsp;</span> <span id="user-content-seat-2">&emsp;<a href="https://j1nray.github.io/Hanime1Server/#seat-B05"><img width="100%" align="top" alt="领取 B05 纪念票" src="website/assets/ticket-B05.svg"></a>&emsp;</span> <span id="user-content-seat-3">&emsp;<a href="https://j1nray.github.io/Hanime1Server/#seat-C07"><img width="100%" align="top" alt="领取 C07 纪念票" src="website/assets/ticket-C07.svg"></a>&emsp;</span></pre>

<details>
<summary>像素电影院 · 四站导览与操作提示</summary>

<!-- tour -->
### [01　售票大厅](https://j1nray.github.io/Hanime1Server/#scene-1)

柜台上还亮着一盏小灯。检票员递来一张票，背面画着一条通向海边的铁路线。

从首页挑选作品，也可以在顶栏搜索。点书签加入「稍后观看」，在「我的收藏库」里按最近加入的顺序连播。

### [02　一号放映厅](https://j1nray.github.io/Hanime1Server/#scene-2)

列车穿过落日下的跨海大桥。银幕上的光从第一排一直漫到最后一排。

播放器里按 `U` 打开连播与队列，按 `N` 或 `P` 切集。按 `S` 打开字幕面板，可以载入本地字幕并调整样式。

### [03　放映室](https://j1nray.github.io/Hanime1Server/#scene-3)

门缝里漏出一束金色的光。老放映机还在转，窗外刚好能看见整块银幕。

在桌面视频详情页点「手机遥控」。让手机和服务端连入同一可信网络，再扫码控制播放。二维码 120 秒内有效，只供一台手机领取。

### [04　散场天台](https://j1nray.github.io/Hanime1Server/#scene-4)

片尾字幕放完了。天台上，一只黑猫望着远处的灯火，等最后一班列车经过。

下次打开首页，可以从「继续观看」接着播放。需要迁移资料库时，在「备份与迁移」导出 JSON，视频文件和下载队列不包含在内。

<!-- /tour -->

</details>

![Hanime1Server v1.0.0 首页，展示今日精选、继续观看和固定栏目（演示数据）](docs/screenshots/v1.0.0/home-dark.png)

## 下载与安装

| 平台 | 安装方法 | 运行数据 |
| --- | --- | --- |
| Windows 10 / 11 x64 | 下载 `windows-x64-setup.exe` 结尾的文件，安装后打开开始菜单中的 Hanime1Server。需要 Microsoft Edge WebView2 运行时。 | `%LOCALAPPDATA%\Hanime1Server`，下载默认保存在系统下载目录下的 `Hanime1Server` |
| Android 8.0+，ARM64 或 x86_64 | 下载并安装 `android.apk` 结尾的文件，使用较新的 Android System WebView。 | 应用私有目录，卸载会删除应用内资料和下载 |
| 自托管 | 见下方快速开始，支持 Python 或 Docker。 | 由部署目录与环境变量决定 |

安装版与原源码版分别管理数据库，已有用户可先在「系统设置 → 备份与迁移」导出资料库，安装后再导入。JSON 备份不含下载队列和视频文件，迁移完成前请保留原目录。

**检查更新**　打开「系统设置 → 安装与更新」。默认在应用位于前台时向 GitHub 查询最新正式版，同一设备的同一浏览器存储空间每 24 小时最多自动请求一次。关闭立即生效，可随时手动检查。检查不发送收藏、观看记录或下载清单。新版本通过横幅提示，点击后手动下载安装，关闭提示只略过该版本。

**升级**　先备份资料并退出运行中的旧版，再用同平台的新安装包覆盖安装。Android 从 v1.0.0 升级后首次启动可能需要等待约一分钟，请勿卸载旧版。Windows 安装包未做 Authenticode 签名，安卓包已使用项目密钥签名。下载后可对照 Release 中的 `SHA256SUMS.txt` 核对文件。

**运行边界**　桌面版默认仅监听 `127.0.0.1:17801`。需用局域网遥控时，在上述 Windows 数据目录下的 `.env` 设置 `HOST=0.0.0.0` 和独立的 `ACCESS_PASSWORD`，重启桌面应用，只向可信内网开放端口。Android 固定使用 `127.0.0.1:17802`，不支持桌面文件管理器及电源操作。退出桌面应用或安卓后台进程被系统回收后，内置服务会停止。需持续运行下载和定时任务时建议自托管。

## 界面预览

以下为浏览器实拍。**v1.1.1** 修复双端在线播放与下载，更新了版本检查截图。其余页面沿用界面相同的 v1.1.0 和 v1.0.0 截图。作品、风景封面、观看记录与下载任务均为演示数据。点击截图可查看原图。

| 新番速览 · 按年月和类型分页 | 栏目搜索 · 按勾选顺序播放或批量下载 |
| --- | --- |
| ![新番速览的封面轮播、月份选择和分页](docs/screenshots/v1.0.0/releases.png) | ![栏目内搜索、选播和批量下载浮栏](docs/screenshots/v1.1.0/channel.png) |

| 首页 · 亮色主题 | 全站搜索 · 高级筛选 |
| --- | --- |
| ![亮色首页和继续观看](docs/screenshots/v1.0.0/home-light.png) | ![按类型、年月和标签筛选](docs/screenshots/v1.0.0/search.png) |

### 移动端布局

以下为 412 像素宽的浏览器视图，展示小屏布局。

| 首页 | 新番速览 | 安装与更新 |
| --- | --- | --- |
| ![窄屏首页](docs/screenshots/v1.0.0/mobile-home.png) | ![窄屏月份和类型筛选](docs/screenshots/v1.0.0/mobile-releases.png) | ![窄屏自动更新检测开关](docs/screenshots/v1.1.1/mobile-updates.png) |

<details>
<summary>播放与收藏 · 稍后观看、观看历史、连播队列和字幕</summary>

| 稍后观看 · 连续播放 | 观看历史 · 从上次位置继续 |
| --- | --- |
| ![稍后观看队列](docs/screenshots/v1.0.0/later.png) | ![观看进度与批量管理](docs/screenshots/v1.0.0/history.png) |

| 播放详情 · 队列切集 | 播放器 · 连播模式 |
| --- | --- |
| ![播放器下方的播放队列](docs/screenshots/v1.1.0/player.png) | ![按 U 打开的连播与队列面板](docs/screenshots/v1.1.0/playback.png) |

按 `I` 调整快进和快退步长（默认 5 秒），也可以设置片头片尾跳过规则。

![播放器的步长与跳过设置](docs/screenshots/v1.1.0/seek.png)

按 `S` 打开字幕面板，可加载本地字幕、调整字号和预览样式。

![播放器的字幕与样式面板](docs/screenshots/v1.1.0/subtitle.png)

</details>

<details>
<summary>下载与设置 · 本地播放、目录选择、栏目排序和更新检测</summary>

| 下载管理 · 进度与本地播放 | 下载设置 · 选择文件夹 |
| --- | --- |
| ![下载进度、播放与打开所在目录](docs/screenshots/v1.1.0/downloads.png) | ![下载目录、限速和并发设置](docs/screenshots/v1.0.0/download-settings.png) |

| 顶栏栏目 · 调整顺序 | 安装与更新 · 每日检查 |
| --- | --- |
| ![拖动或使用箭头为栏目排序](docs/screenshots/v1.0.0/channels.png) | ![查看当前版本和手动检查更新](docs/screenshots/v1.1.1/updates.png) |

</details>

<details>
<summary>其他界面语言 · English / 繁體中文</summary>

| English · MMD | 繁體中文 · 新番速覽 |
| --- | --- |
| ![MMD channel in English](docs/screenshots/v1.0.0/channel-en.png) | ![繁體中文新番速覽](docs/screenshots/v1.0.0/releases-tw.png) |

</details>

## ✨ 功能特性

- **[手机扫码遥控](#手机扫码遥控)**　桌面显示一次性二维码，手机控制当前网页播放器，双向同步进度、播放状态、音量、静音、倍速和上下集。
- **栏目搜索**　顶栏始终搜索全站，栏目内的搜索框保留栏目和筛选条件。排序和时长可直接切换，默认折叠的「高级筛选」可查找标签、组合多项条件。清空条件保留当前栏目。筛选状态随链接保存。热门标签使用原站表单值查询，旧链接里的简体标签会自动匹配唯一对应的原站值。
- **自定义顶栏**　首次使用默认依次显示里番、泡面番、MMD、AI生成、新番、新番预告。已有自定义配置会保留，可在「系统设置 → 顶栏栏目」拖动、用箭头调整顺序或恢复默认。点首页栏目标题旁的图钉即可固定或取消，包含泡面番、Motion Anime 等实际返回的分区，以及排行榜和继续观看。空间不足时打开四方格菜单查看，偏好保存在本机浏览器。
- **设置导航**　桌面端可直接选择分类，或搜「限速」「代理」「Webhook」等词后按回车。窄屏使用顶部分类选择器。切换分类保留草稿，分类旁标出未保存项数。可用 Ctrl+S 或 ⌘S 保存。「保存并生效」和「还原修改」作用于全部待保存配置。
- **稍后观看连播**　从搜索结果点书签加入队列，再点一次移除，可勾选「隐藏已看完」过滤当前页。在「我的收藏库 → 稍后观看」点「连续播放稍后观看」，按最近加入优先的顺序播放。启用「跳过已看完」时从首个未看完的条目开始，全部看完则从第一部重播。可在详情页调整连播模式，播放结束不会移除条目。
- **批量管理**　在详情页的「字幕与样式」里多选并移除本次加载的字幕，原始文件保留。进入「片头片尾跳过 → 管理本机规则」可勾选并确认删除多条规则。规则保存在当前浏览器，删除本片规则后可继承系列规则。

<details>
<summary>查看全部模块和功能说明</summary>

| 模块 | 说明 |
| --- | --- |
| 🏠 首页 | 今日精选轮播（Banner）、**继续观看**（来自观看历史，带进度条，一键续播）、最新里番 / 最新上市 / 最新上传 / 他们在看 / AI生成 / 泡面番 分区横滑、本日排行 & 本月排行 |
| 🔍 搜索 | 栏目内搜索、排序、影片时长、发布年月、标签查找与多选、宽泛匹配；**最近搜索**与**热门标签**快捷筛选；已选条件标签化、分页；筛选状态与 URL 同步可分享 |
| 🎬 详情与播放 | 清晰度切换（保持进度）、Plyr 播放器、续播提示与「从头播放」、**播完自动连播（倒计时可取消；关闭自动连播时展示静态待播卡，可一键开启倒计时）**、**四种连播模式（顺序 / 列表循环 / 单集循环 / 随机连播）与「跳过已看完」**（手动切集始终不跳过）、**播放器内上一部 / 下一部悬浮按钮与切集队列入口（`N` / `P` 切集、`U` 连播与队列面板，全屏可用，窄屏面板停靠到播放器下方）**、**详情页播放队列横滑条（`?playlist=id` 上下文，含实时进度与一键跳集）**、**系列作品每集进度条与「已看完」标记**、**记住清晰度 / 音量 / 倍速**、**清晰度加载失败自动降级与重试浮层**、**外挂字幕（SRT / VTT / ASS / SSA 本地多选或链接加载，字号 / 颜色 / 底色 / 位置 / 描边样式记忆，`C` 键循环切换）**、**片头 / 片尾自动跳过（按本片或本系列记忆，本片优先于系列，手动跳过与「重看片头」）**、**全套键盘快捷键与 `?` 快捷键说明弹窗**、**加入播放列表菜单（可现场新建）**、相关推荐、标签跳转、简介展开、复制链接 |
| 📺 外部播放器 | 详情页「外部播放」面板支持 **PotPlayer（`potplayer://` 默认协议）/ VLC（`vlc://` 协议）一键调起**、**导出 `.m3u` 播放列表**（双击文件用系统默认播放器打开，附 VLC `start-time` 起播标签）、**MPV / VLC / PotPlayer 启动命令生成与复制**（自动携带 `--start` / `--start-time` / `/seek=HH:MM:SS.mmm` 起播参数与当前播放进度）、**复制播放地址**；可选清晰度与起播位置（从当前进度精确读取 `<video>` 秒数或从头）；地址走本服务代理自动带上游 Referer；**HMAC 资源级短时签名**（绑定精确流 URL 或本地下载文件，默认 6 小时、上限 24 小时，启用访问密码时外部播放器**无需 Cookie 即可拉流与拖动 Range**，改密自动失效） |
| 💬 评论 | 评论列表与楼中楼回复按需加载 |
| 📥 下载管理 | 并发队列（可配置上限）、**任务优先级（高 / 普通 / 低）**、**下载队列拖动 / 上下移排序**、**按时段自动限速（支持跨午夜，服务器本地时间生效）**、大文件多连接分段并行、断点续传（暂停/重启/失败重试）、**单连接断线自动重试续传**、全局限速、按系列归档、**系列 / 播放列表一键批量下载**、**全部暂停 / 全部继续 / 清理已完成**、下载完成/失败全局提示、**下载目录占用与磁盘剩余统计**、WebSocket 实时进度、服务重启自动恢复任务 |
| 🔔 通知与收尾 | **浏览器桌面通知**（标签页后台 / 窗口未聚焦时弹出系统通知，需授权）；**Webhook 推送**（完成 / 失败 / 全部完成 / **计划任务失败告警**可分别订阅，通用 JSON 或钉钉 / 企业微信 / 飞书机器人格式，设置页可测试发送）；**全部任务成功完成后自动休眠 / 关机**（0~3600 秒可调倒计时，任意页面顶部横幅随时取消；`POWER_ACTION_DRY_RUN=true` 可先试跑） |
| 📚 我的收藏库 | 收藏、稍后观看、观看历史（记录播放进度，一键续播 / 重新观看 / 清空）；**观看历史支持关键词搜索、观看中 / 已看完筛选、全选当前结果、多选批量删除** |
| 📃 播放列表 | 自定义合集：新建 / 改名 / 简介 / 删除、加入作品（可现场新建合集）、上移下移排序、移出条目；**条目实时显示观看进度条、「看到 xx:xx（xx%）」与「已看完」徽章及已看统计**；**开启「跳过已看完」后「播放全部」自动变为「继续播放（第 k 部）」并附「从头播放」入口**；合集页可直接调整自动连播 / 循环模式 / 跳过已看完偏好；「下载全部」可选清晰度整单入队；移动端适配 |
| 📦 备份与迁移 | **一键导出备份 JSON**（收藏、稍后观看、观看历史、播放列表，可选包含站点 / 代理 / 限速 / Webhook 等设置，绝不含访问密码与路径）；**导入支持合并（只补缺失、同名合集追加）与覆盖（先清空再写入）**，导入前预览内容与数量、可同时应用设置；**下载一致性的 SQLite 数据库快照（`.sqlite3`）**；显示上次导出 / 导入时间与数据库大小 |
| 🩺 数据体检与清理 | **只读体检**：失效下载记录、临时残留（`.tmp` / `.part` / `.crdownload`）、未关联文件、孤儿合集条目、损坏的资料库快照、未引用的图片缓存，并统计下载目录 / 图片缓存 / 数据库占用；**一键清理安全项**（不删除已下载视频、不触碰正在下载的任务），**未关联文件单独确认**后清理；清理后立即刷新报告与「上次清理」时间，失效下载记录同步从前端队列移除 |
| ⏰ 定时计划任务 | 按**服务器本地时间**自动执行：**备份**（JSON 归档到 `data/backups/`，按保留 1~30 份轮换、可选含设置）、**体检清理**（自动清理安全项，不动未关联文件与视频）、**缓存清理**（内存缓存 + 图片缓存）；支持「每天 HH:MM」或「固定间隔 15~10080 分钟」，可新建 / 启停 / 立即执行 / 删除；**本地备份归档列表**支持下载与删除；**执行历史**记录每次手动 / 定时执行的结果、耗时、来源与失败告警状态（已告警 / 未告警原因），可按结果筛选、分页加载与清空（保留最近 500 条，删除任务不删历史）；**失败告警**在任务失败时通过 Webhook `schedule_failed` 推送（含连续失败次数），告警失败不影响任务记录；服务重启后按持久化计划继续，停机期间错过的任务只补跑一次 |
| 🗓️ 新番速览 | 按年月和类型分页浏览「最新上市」新作，默认里番，可切换全部类型，链接保留所选月份、类型与页码 |
| 🎞️ 封面轮播 | 新番速览与里番等分类页每 2 秒切换当前页的作品封面，背景随封面渐变。悬停或键盘聚焦时暂停，也可手动切换 |
| ⚙️ 系统设置 | 抓取模式（自动 / 直连 / CF Bypass）、代理、过盾服务、保活、并发、限速、**限速时段编辑器（增删时段、实时校验重叠、显示当前命中时段与服务器时间）**、分段数、默认清晰度、**通知与收尾（桌面通知 / Webhook / 自动休眠关机）**等，保存后热生效并写入 `.env` |
| 🌐 界面语言 | **简体中文 / 繁體中文 / English** 三语切换（顶栏下拉、登录页右上角、设置页「界面语言」卡片）；支持 `?lang=en` / `?lang=zh-TW` 临时指定，偏好保存在本机浏览器；切换立即生效（含弹窗与提示） |
| 🔐 访问保护 | 可选访问密码（`ACCESS_PASSWORD`）：独立登录页、HttpOnly Cookie 会话（30 天）、接口 / 播放转发 / 下载文件 / WebSocket 全链路鉴权、设置页一键退出登录 |
| 📲 PWA 应用 | 可安装到桌面 / 手机主屏幕：Web App Manifest + 192 / 512 / maskable 图标；Service Worker 缓存界面外壳与带指纹静态资源，接口、媒体流与 Range 请求**永不缓存**；设置页「安装到本机」按钮 |
| 🎨 界面 | 暗色 / 亮色双主题（`localStorage` 持久化，支持 `?theme=light` 临时指定）、响应式布局 + 移动端底部标签栏、骨架屏、全局 Toast |
| 🛡️ 稳健性 | 上游抓取失败自动重试与清晰提示；播放失败自动降级清晰度；下载断线自动重试续传；图片代理 + 磁盘缓存 + 直连回退；媒体代理域名白名单防 SSRF；简繁自动转换；SQLite 旧库启动自动迁移 |

</details>

## 🛠️ 技术架构

项目参考了 [heisenyu/hanime-server](https://github.com/heisenyu/hanime-server) 的设计思路，使用 FastAPI 与 Vue 3 实现。

```
backend/  Python 3.10+ · FastAPI · SQLite(aiosqlite) · httpx · BeautifulSoup/lxml · OpenCC
frontend/ Vue 3 · TypeScript · Vite · Pinia · Vue Router · Plyr · 自研轻量 i18n（无第三方 i18n 运行时）
```

- **单端口部署**：后端在 `/api` 下提供 REST + WebSocket 接口，同时托管 `frontend/dist` 构建产物；生产环境只需暴露一个端口（默认 `8000`）。
- **抓取层 `core/fetcher.py`**：三种模式统一封装 —— 直连/代理、外部 CF Bypass 过盾服务（`x-hostname` 头 + Cookie 保活）、`curl_cffi` 浏览器指纹回退；自动识别 Cloudflare 验证页并重试。
- **解析层 `scraper/parsing.py`**：纯函数解析器，兼容站点新旧两套模板（`video-item-container` / `home-rows-videos-div` / `related-doujin-videos` 等），并用测试夹具固化行为。
- **下载引擎 `services/download_service.py`**：基于 `asyncio` 的任务调度器，分段写文件（`seek` 定位）、进度落库、令牌桶限速、WebSocket 广播；任务状态机 `queued → downloading → completed / paused / failed`；单连接下载断线自动重试续传，分段下载每段独立重试；支持批量创建与批量操作。调度顺序为「优先级高 → 普通 → 低」，同优先级按 `queue_order`（可拖动 / 上下移调整）再按创建时间；限速由 `core/schedule.py` 按当前本地时间解析限速时段（支持跨午夜窗口、未命中回退全局限速、窗口内 0 表示不限速）。
- **通知与收尾 `services/notify_service.py` / `core/power.py`**：`Notifier` 按 `webhook_format` 组装载荷（通用 JSON / 钉钉·企业微信 / 飞书 text），在任务完成、失败、「全部完成」状态跃迁以及**计划任务执行失败**（`schedule_failed`，含任务名、动作、触发来源 `manual`/`schedule`、执行记录 ID、连续失败次数与错误摘要，请求头 `X-Hanime1-Event: schedule_failed`）时推送；`DownloadManager` 以 armed 标志保证「全部完成」一次批次只触发一次（存在失败 / 暂停任务时不触发，要求全部任务都 completed）；`post_download_action` 在全部完成时启动可取消倒计时，到期在线程中执行平台固定命令（Windows `shutdown /s /t 0` / `SetSuspendState`，Linux `systemctl poweroff|suspend`，macOS `osascript` / `pmset sleepnow`）；`POWER_ACTION_DRY_RUN=true` 只记日志不真正执行；退出服务或修改收尾配置时自动取消待执行倒计时。
- **桌面通知 `stores/desktopNotify.ts`**：浏览器 Notification API，开关与偏好存 `localStorage`，仅在页面隐藏 / 窗口未聚焦时弹出；WebSocket 收到完成 / 失败 / 全部完成时与 Toast 同步触发。
- **缓存**：带 TTL 的 LRU 缓存 + 单飞（single-flight）防击穿；图片磁盘缓存按 URL 哈希存储。
- **访问保护 `core/auth.py`**：可选 `ACCESS_PASSWORD`；会话 Cookie 保存由密码派生的 HMAC 令牌（HttpOnly、SameSite=Lax、30 天），常量时间比较；HTTP 中间件保护 `/api/*`，WebSocket 握手单独校验。
- **数据层**：SQLite（WAL）启动时执行幂等迁移 `MIGRATIONS`（旧库自动 `ALTER TABLE` 补列，例如 `downloads.priority`、`downloads.queue_order`）；`playlists` / `playlist_items` 为合集与有序条目（位置重排、去重加入、级联维护）；`meta` 表保存上次备份导出 / 导入时间等键值；`Database.transaction()` 为批量写入提供整体提交 / 回滚，`snapshot_to()` 用 `VACUUM INTO` 导出一致的数据库快照。
- **备份与迁移 `services/backup_service.py`**：导出 JSON 携带 `app` / `version` / `exported_at` / `counts` 与 `data`（收藏、稍后观看、历史、播放列表及可选的 23 项可迁移设置；不含访问密码与目录路径）。导入在单个事务内执行：`merge` 只补充不存在的条目（收藏 / 稍后观看 / 历史按 `video_id`，播放列表按名称匹配并将缺失作品追加到末尾），`replace` 先清空五张表再写入；无效或重复条目计入 `skipped` 并在结果消息中说明。导入设置前先复用设置接口的归一化与校验函数（`settings_api.normalize_settings_update`），验证失败不会写入任何数据；成功后复用 `apply_settings_updates` 热生效并持久化 `.env`。`POST /api/backup/import` 请求体上限 8 MB。
- **播放器进阶 `components/VideoPlayer.vue` + `utils/subtitle.ts` + `utils/playbackRules.ts`**：关闭 Plyr 自带键盘监听（`keyboard.focused/global = false`）避免重复触发，统一在组件内处理快捷键（忽略输入框 / 文本域 / 下拉框 / contenteditable 焦点与 Ctrl/Cmd/Alt 组合键）。外挂字幕在本地解析（SRT 序号与时间轴、WebVTT `NOTE`/`STYLE` 跳过与设置参数剥离、ASS `Format` 字段定位与 `Dialogue` 逗号保留、`{…}` 覆盖标签、`\N` 换行、HTML 标签与实体清理），以**纯文本插值**渲染在自定义字幕覆盖层（不拼接 `innerHTML`），并 Teleport 到 Plyr 容器内保证全屏可见；字幕列表仅保留在当前页面会话，样式写入 `localStorage`（`h1:subtitle_style_v1`）。跳过规则存于 `localStorage`（`h1:skip_rules_v1`），键为 `video:{id}` 或 `series:{name}`，生效顺序「本片 > 本系列」，阈值小于 2 秒视为关闭；手动「重看片头」在当次播放内抑制自动跳过。窄屏（≤760px）字幕 / 跳过 / 连播队列面板自动 Teleport 到播放器下方的 `#player-panel-dock` 页面停靠区，避免在 16:9 小画面内挤压。
- **连播与队列进阶 `utils/autoplay.ts` + `VideoView.vue` / `VideoPlayer.vue` / `PlaylistView.vue`**：连播偏好（`autoplay` 自动连播开关、`loopMode` 顺序 / `loop-all` / `loop-one` / `shuffle`、`skipWatched` 跳过已看完）持久化到 `localStorage`（`h1:autoplay_prefs_v1`），并通过 `storage` 事件跨标签页同步。纯函数 `pickNextItem` 统一计算目标条目：**手动切集（左右悬浮按钮、队列卡片、`N`/`P` 键）始终不跳过已看完条目**，`loop-all` 下手动切集首尾相接；**自动连播**在 `skipWatched` 开启时略过已看完条目（返回略过数量供卡片展示），全部候选均已看完时返回空（不死循环、停留在当前页并提示）；`loop-one` 只拦截自动播完重播本片，不影响手动切集。关闭「自动连播」时播完展示**静态待播卡片**（不倒计时，可一键「立即播放」或「开启倒计时连播」）。后端合集详情通过 `LEFT JOIN watch_history` 直接返回每个条目的 `watch_position / watch_duration / watch_finished`，另提供 `POST /api/library/history/lookup`（最多 500 个 ID、去重）供系列轨道批量获取进度；详情页在播放时用本地状态实时刷新当前项进度。**仅打开页面（未播放、进度为 0 的初始 `timeupdate`）不会覆盖已有的「已看完」状态**（播放器与详情页双重忽略 ≤0.5 秒的未播放初始上报）。
- **外部播放器 `components/ExternalPlayerButton.vue` + `utils/externalPlayer.ts` + `core/auth.py`**：`POST /api/media/external-play`（登录态）为单一资源签发 HMAC-SHA256 签名（密钥为访问密码；未启用密码时接口本身公开）：在线视频签名绑定**完整上游流 URL**（`/api/media/stream?url=…&exp=…&sig=…`，不可换用其它 URL），本地文件签名绑定 `/api/downloads/file/{video_id}`（必须已完成下载且文件存在）；`auth_guard` 对这两个精确路径校验 `exp`/`sig` 通过则放行无 Cookie 请求（含 `HEAD`）。媒体转发 `/api/media/stream` 与本地文件接口新增 `HEAD` 支持：上游 `HEAD` 只读响应头并立即关闭连接，上游返回 `405/501` 时回退 `Range: bytes=0-0` 探测。前端在面板打开时预取签名地址，点击协议按钮时在用户手势内**同步**触发临时 `<a>`（阻止合成事件冒泡以免触发「点击外部关闭」）；命令行支持 MPV `--start`、VLC `--start-time`、PotPlayer `/seek=HH:MM:SS.mmm`，`.m3u` 含 `#EXTVLCOPT:start-time`。注：Chrome 130+（`StandardCompliantNonSpecialSchemeURLParsing`）会把 `potplayer://http://…` 规范化为 `potplayer://http//…`（现代 PotPlayer 已兼容 `http//`）；VLC 默认安装不一定注册 `vlc://` 协议，因此 `.m3u` 与命令行为零依赖通用兜底。
- **数据体检与清理 `services/maintenance_service.py`**：只读扫描数据库、下载目录与图片缓存。失效下载记录按状态 `completed` 且文件缺失判定（只删数据库记录，运行中的任务会经 `DownloadManager.delete` 移除并广播 `removed`）；临时残留按后缀 `.tmp` / `.part` / `.crdownload` / `.download` 判定；未关联文件 = 下载目录中不在任何任务 `filename` 集合内的文件（引用的文件名同时取自数据库与内存快照，避免误伤正在下载的文件；仅显式 `orphan_files` 动作才删除，并在之后回收空子目录）；孤儿合集条目按 `playlist_id NOT IN (SELECT id FROM playlists)` 判定；损坏记录 = 快照非法 JSON 或 `video_id` 不匹配；未引用图片缓存按 `sha1(cover_url)` 与资料库 / 合集封面比对得出。清理完成后写入 `meta.last_cleanup_at` 并返回最新报告；安全清理不包含未关联文件。
- **定时计划任务 `services/scheduler_service.py`**：`scheduled_jobs` 表持久化任务（动作 `backup` / `health_cleanup` / `cache_cleanup`，触发 `daily`（HH:MM）或 `interval`（15~10080 分钟），启用开关、备份保留份数 / 是否含设置、下次运行 / 上次运行 / 状态与消息）。`compute_next_run` 按服务器本地时间计算下一次运行（每日已过则次日，正好等于当前时刻也取次日）；`tick()` 执行到期任务并把 `next_run_at` 推进到未来（停机期间错过的任务重启后只补跑一次）；`start()` 在应用 lifespan 中启动后台循环（每 15 秒检查），`shutdown()` 取消。执行动作复用现有服务：备份调用 `BackupService.build_export()` 写入 `data/backups/hanime1server-backup-YYYYMMDD-HHMMSS[-N].json`（同秒连续执行按最大序号递增，保证排序稳定）并按保留份数轮换；体检清理调用 `MaintenanceService.cleanup(SAFE_CLEANUP_ACTIONS)`；缓存清理调用视频内存缓存与图片缓存清理。归档文件名经严格正则校验后定位在 `data/backups` 内，提供列表 / 下载 / 删除接口。`schedule_runs` 表记录每次执行（任务名与动作使用执行时快照，删除任务后历史仍保留）：`run_job(job_id, source="manual"|"schedule")` 记录状态、消息、起止时间、耗时、告警是否发送与原因；失败时统计该任务连续失败次数并调用 `Notifier.notify_schedule_failed()`（未配置 / 未启用 / 未订阅 / 请求失败均写入 `alert_detail`，不影响任务失败落库）；每次写入后裁剪至最近 500 条；`list_runs()` 支持按任务、结果筛选、分页与全局摘要（总数 / 成功 / 失败 / 最近失败时间），`clear_runs()` 可按任务或全部清空。文件系统类失败只保留 `strerror`（不把服务器绝对路径写入界面与告警）；备份目录被同名文件阻塞时归档列表按空处理。
- **多语言 `frontend/src/i18n/`**：运行时不改动中文源码，通过 TreeWalker + `MutationObserver` 翻译文本节点与 `placeholder` / `title` / `aria-label`，并用 WeakMap 保留原文以支持任意次切换与 Vue 局部更新；`data-no-i18n` 子树跳过；站内确认弹窗使用同一套翻译。英文为 700+ 词条词典 + 动态文案正则规则；繁体基于 OpenCC 系词表（约 3900 字 + 950 短语）并叠加台湾习惯用语覆盖（如 视频→影片、缓存→快取、队列→佇列）；`?lang=` 与 `localStorage` 持久化。
- **PWA**：手写 Service Worker（`public/sw.js`）—— `/assets/*` 缓存优先、页面导航网络优先并回退缓存 `index.html`、`/api/*` 与带 `Range` 的请求完全不拦截；`manifest.webmanifest` + 192 / 512 / maskable 图标；后端为 `/sw.js`、`/manifest.webmanifest` 显式设置 MIME 与 `no-cache`。

### 目录结构

```
Hanime1Server/
├── backend/
│   ├── app/
│   │   ├── api/endpoints/   # videos / media / downloads / library / playlists / settings / backup / maintenance / schedules / system
│   │   ├── core/            # fetcher、cache、文本工具、限速时段 schedule、错误类型、访问保护、关机/休眠命令
│   │   ├── db/              # aiosqlite 访问层与表结构（含自动迁移、事务、meta、快照导出、计划任务表与执行历史）
│   │   ├── schemas/         # Pydantic 模型（API 契约，含备份文件、体检报告与计划任务结构）
│   │   ├── scraper/         # 站点解析器 + 上游客户端
│   │   ├── services/        # 视频、下载（优先级/队列顺序/限速时段/重试/批量）、通知、资料库、播放列表、备份迁移、数据体检、定时调度、媒体代理
│   │   ├── config.py        # 配置加载与 .env 写回（含限速时段 JSON、Webhook / 收尾动作）
│   │   ├── container.py     # 应用级单例容器
│   │   └── main.py          # FastAPI 应用（生命周期、异常处理、导入大小守卫、SPA 托管）
│   ├── tests/               # 单元与集成测试、HTML 和 JSON 夹具
│   ├── tools/mock_upstream.py  # 本地模拟上游（离线演示 / 联调）+ demo_assets/demo.mp4 演示视频
│   ├── main.py              # 启动入口
│   ├── requirements.txt / requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── api/             # fetch 封装与业务 API
│   │   ├── components/      # 播放器、卡片、轮播、评论、Toast、语言切换、倒计时横幅等
│   │   ├── i18n/            # 轻量多语言：词典、规则、繁简词表与 DOM 翻译
│   │   ├── stores/          # 主题、下载(WebSocket/收尾状态)、桌面通知、Toast、鉴权、PWA
│   │   ├── views/           # 首页 / 搜索 / 详情 / 新番 / 下载 / 收藏库 / 播放列表 / 设置 / 登录 / 404
│   │   ├── styles/          # 设计令牌（双主题）与基础样式
│   │   └── utils/           # 格式化、站内查询串转换、搜索历史、字幕解析 subtitle、跳过规则 playbackRules
├── packaging/               # Windows 桌面端、Android 应用和签名脚本
├── scripts/                 # start / dev 脚本（Windows PowerShell 与 bash）
├── docs/screenshots/        # 按版本保存的界面预览
├── Dockerfile / docker-compose.yml
└── .env.example
```

## 🚀 快速开始

### 源码版环境要求

- Python **3.10+**（已在 3.13 验证）
- Node.js **18+**（已在 22 验证，仅构建前端时需要）
- 可选：Docker（想用容器部署或内置 CF Bypass 过盾服务时）

### 方式一：Windows 一键脚本（推荐）

在项目根目录打开 PowerShell：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

脚本会自动创建 `backend\.venv`、安装依赖、构建前端并启动服务，随后访问：<http://localhost:8000>

> 修改前端代码后重新构建：`cd frontend && npm run build`；开发调试请用 `scripts\dev.ps1`（后端 8000 热重载 + 前端 5173，已代理 `/api`）。

### 方式二：手动启动

```powershell
# 1. 后端
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 可选：TLS 指纹回退（直连被 Cloudflare 拦截时多一层机会）
.\.venv\Scripts\python.exe -m pip install "curl_cffi>=0.7"

# 2. 前端（另开终端或先执行）
cd ..\frontend
npm install
npm run build

# 3. 启动（在 backend 目录）
.\.venv\Scripts\python.exe main.py
```

- 前端界面：<http://localhost:8000>
- 接口文档（Swagger）：<http://localhost:8000/api/docs>
- 仅后端开发：`uvicorn app.main:app --reload --port 8000`（此时按 `frontend` 的 `npm run dev` 访问 5173 端口）

Linux / NAS：`bash scripts/start.sh`；开发模式 `bash scripts/dev.sh`。（脚本未覆盖的情况可完全参照上面的手动步骤。）

### 方式三：Docker Compose

```bash
docker compose up -d --build
# 访问 http://localhost:8000
```

- 数据卷：`./data/db`（SQLite 与缓存）、`./data/downloads`（已下载的视频）。
- 需要过盾服务时：

```bash
CF_BYPASS_URL=http://cf-bypass:8000 docker compose --profile bypass up -d --build
```

- Docker 部署时请在 `docker-compose.yml` 的 `environment` 或根目录 `.env` 中配置参数（容器内面板保存的配置在重建容器后以环境变量为准）。

### 配置说明（`.env`）

复制 `.env.example` 为 `.env`（项目根目录或 `backend` 目录均可），或在「系统设置」页面中修改（自动写回 `.env` 并热生效）。常用项：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `PORT` | `8000` | 服务端口 |
| `CORS_ORIGINS` | 空 | 默认同源。确需跨域时用逗号分隔可信的完整前端来源。已有配置为 `*` 的实例需手动收紧。 |
| `ACCESS_PASSWORD` | 空（不启用） | 访问密码；设置后页面、接口、播放、下载与 WebSocket 都需先登录（仅能通过环境变量 / `.env` 配置，修改后旧会话自动失效） |
| `BASE_URL` | `https://hanime1.me` | 上游站点地址 |
| `FETCH_MODE` | `auto` | `auto`（有 Bypass 地址走 Bypass，否则直连）/ `direct` / `bypass` |
| `USE_PROXY` / `PROXY_URL` | `false` / 空 | 抓取、搜索、播放代理走 HTTP(S)/SOCKS5 代理 |
| `USE_DOWNLOAD_PROXY` / `DOWNLOAD_PROXY_URL` | `false` / 空 | 下载独立代理（默认直连） |
| `CF_BYPASS_URL` | 空 | 外部 CF Bypass 过盾服务地址，如 `http://127.0.0.1:8000` |
| `CF_KEEPALIVE_ENABLED` / `CF_KEEPALIVE_INTERVAL` | `true` / `600` | 过盾凭证保活 |
| `MAX_CONCURRENT_DOWNLOADS` | `3` | 同时下载数（1~16） |
| `DOWNLOAD_SEGMENTS` | `4` | ≥16MB 且支持 Range 的文件并行分段数（1~8） |
| `DOWNLOAD_SPEED_LIMIT_KB` | `0` | 全局限速（KB/s），0 不限速；未命中限速时段时使用该值 |
| `SPEED_SCHEDULE_ENABLED` | `false` | 是否启用按时段自动限速 |
| `SPEED_SCHEDULE` | `[]` | 限速时段 JSON 数组：`[{"start":"22:00","end":"08:00","limit_kb":256}]`；支持跨午夜，`limit_kb=0` 表示该时段不限速；建议在设置页可视化编辑并自动写回 |
| `WEBHOOK_ENABLED` / `WEBHOOK_URL` | `false` / 空 | 启用 Webhook 通知与目标地址（`http://` 或 `https://`，设置页可一键测试发送） |
| `WEBHOOK_FORMAT` | `generic` | `generic`（完整 JSON）/ `dingtalk` / `wecom` / `feishu`（机器人 text 格式） |
| `WEBHOOK_EVENTS` | `completed,failed,all_completed` | 订阅的推送事件（逗号分隔） |
| `POST_DOWNLOAD_ACTION` | `none` | 全部下载任务成功完成后的动作：`none` / `sleep` / `shutdown` |
| `POST_DOWNLOAD_DELAY_SECONDS` | `60` | 收尾动作执行前倒计时（0~3600 秒），倒计时期间可在顶部横幅取消 |
| `POWER_ACTION_DRY_RUN` | `false` | 调试开关：`true` 时只记录日志、不真正执行关机 / 休眠（可先试跑验证） |
| `DEFAULT_QUALITY` | `1080p` | 默认下载清晰度（`1080p`/`720p`/`480p`） |
| `AUTO_GROUP_BY_SERIES` | `true` | 系列作品按系列名建子目录 |
| `DATA_DIR` / `DOWNLOAD_DIR` | `backend/data` / 系统下载目录下的 `Hanime1Server` | 数据与下载目录 |
| `MEDIA_ALLOWED_HOSTS` | `hembed.com,hanime1.me` | 媒体代理与图片代理允许的域名后缀（逗号分隔） |

### 网络代理

运行服务的设备需要能访问上游站点。如果无法直连，请先在该设备上科学上网，或按下列步骤为应用配置代理。安装包自带本地服务，不含代理服务。

1. 打开右上角的 **系统设置 → 网络代理**，开启 **抓取与播放代理**。它负责首页、搜索和视频播放转发。
2. 在「代理地址」中填写代理软件提供的地址，例如 `http://127.0.0.1:7890`。仅当代理运行在同一设备且 HTTP 端口为 7890 时才使用这个示例。
3. 点击 **测试代理连通性**。测试通过后点击 **保存并生效**，再到「系统设置 → 上游访问」点击 **测试上游连通性**。
4. 如果能浏览或播放但下载失败，按需开启 **下载使用独立代理**，填写「下载代理地址」并保存。下载不会自动沿用上面的抓取代理，修改对新建或恢复的任务生效。

| 运行方式 | 代理地址如何填写 |
| --- | --- |
| Windows 安装版 | 使用电脑上代理软件的 HTTP 地址和实际端口。 |
| Android 安装版 | `127.0.0.1` 指手机本身。使用电脑代理时，手机与电脑需在同一可信局域网内，代理需允许局域网访问。填写电脑的局域网 IP 和代理端口。 |
| 浏览器连接自托管服务 | 从服务器或容器所在网络判断代理是否可达。容器中的 `127.0.0.1` 指该容器自身。 |

![系统设置中的抓取与播放代理、下载独立代理、连通性测试和保存按钮](docs/screenshots/v1.0.0/proxy.png)

### 上游访问说明（重要）

本项目需要访问目标站点获取页面；不同网络环境下的可用方式：

1. **直连**：本机能直接打开目标站点时零配置可用。若偶发被 Cloudflare 验证页拦截，安装 `curl_cffi` 后会自动尝试浏览器 TLS 指纹回退。
2. **本地代理**　参照[网络代理](#网络代理)分别设置抓取与播放、下载的代理地址。
3. **CF Bypass 过盾服务**：在设置页把抓取模式设为 `CF Bypass 服务`（或 `auto` 并填写地址），地址形如 `http://127.0.0.1:8000` 或 Docker 内的 `http://cf-bypass:8000`。配合 [`sarperavci/cloudflarebypassforscraping`](https://github.com/sarperavci/CloudflareBypassForScraping) 使用。「系统设置 → 上游访问」中的「测试上游连通性」按钮会告诉你当前实际生效的模式与结果。

> 播放代理与下载均由后端发起，因此**只要后端能访问上游即可**，浏览器无需直接连通上游。

### 离线演示（不需要网络）

想在无网络环境查看界面与完整流程，可启动内置的模拟上游。临时数据目录不会隔离 `.env`，要测试保存设置请用独立的项目副本。模拟上游使用测试夹具页面 + 动态生成的封面 SVG；视频源返回一段**真实可播放的 6 秒 H.264 演示视频**并在末尾追加 `free` box 填充到 18MB——浏览器能直接播放演示视频，下载仍会走 4 段并行与断点续传。若 `tools/demo_assets/demo.mp4` 不存在则退回占位字节（此时播放器会显示「播放失败 / 重试」错误态，属预期）。

> 可选：重新生成演示视频（需要 ffmpeg，`pip install imageio-ffmpeg` 可获取）：
> `ffmpeg -y -f lavfi -i testsrc2=size=640x360:rate=24 -t 6 -c:v libx264 -preset veryfast -crf 30 -pix_fmt yuv420p -movflags +faststart -an backend/tools/demo_assets/demo.mp4`

```powershell
# 终端 1：模拟上游（夹具页面 + 动态封面 + 可播放演示视频）
cd backend
.\.venv\Scripts\python.exe tools\mock_upstream.py --port 8901

# 终端 2：后端指向模拟上游
cd backend
$env:NO_PROXY="127.0.0.1,localhost,::1"
$env:FETCH_MODE="direct"
$env:USE_PROXY="false"
$env:USE_DOWNLOAD_PROXY="false"
$env:POWER_ACTION_DRY_RUN="true"
$env:WEBHOOK_ENABLED="false"
$env:BASE_URL="http://127.0.0.1:8901"
$env:MEDIA_ALLOWED_HOSTS="hembed.com,hanime1.me,127.0.0.1"
$env:DATA_DIR="$env:TEMP\h1-demo\data"
$env:DOWNLOAD_DIR="$env:TEMP\h1-demo\downloads"
.\.venv\Scripts\python.exe main.py
```

然后访问 <http://localhost:8000> 即可体验完整流程（数据写入临时目录，不污染正式数据）。

## 手机扫码遥控

1. 桌面端打开视频详情页，按「手机遥控」。有访问密码时请先在桌面登录。桌面首次播放若被浏览器拦截，先手动点一次播放。
2. 手机和服务端接入同一可信网络。若桌面使用 localhost，选择手机能访问的局域网地址，再用手机相机扫描。二维码在浏览器内生成，有效期 120 秒，仅供一台手机领取。请勿分享截图或链接。
3. 手机只接收当前标题、播放状态与控制能力。拖动进度或音量后松手提交。上下集取自当前系列、合集、稍后观看或临时选播队列，包括本地连播。切集保留连接。
4. 任一端点「断开遥控」或桌面离开详情页即结束会话。手机网络短暂中断可自动重连，服务端保留 60 秒。刷新页面、服务重启或配对失效后需重新扫码。

**连接排查**　`127.0.0.1`、`localhost` 只指向扫码设备本身。检查 `HOST`、端口映射和防火墙的局域网访问范围。Docker、虚拟网卡或多网卡环境下，若候选地址不可达，请从桌面直接用手机能访问的服务地址打开详情页再配对。反向代理需转发 WebSocket 升级，保留原始 Host 和 Origin，并正确传递外部协议。当前服务使用单进程。明文 HTTP 无法保护网络传输，建议在可信网络使用 HTTPS 和访问密码，避免公开暴露端口。

**升级**　本轮新增前端依赖 `qrcode.vue`。从源码升级时在 `frontend/` 执行 `npm ci` 和 `npm run build`，更新后端并重启。无需迁移数据库。

## 🔌 API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET / POST | `/api/auth/status` `/api/auth/login` `/api/auth/logout` | 访问保护状态 / 登录 / 退出（启用密码后，除健康检查外唯一免登录的接口） |
| GET | `/api/system/health` `/api/system/stats` | 健康检查、运行统计（下载计数、当前生效限速与命中时段、缓存、下载目录占用与磁盘剩余） |
| GET | `/api/videos/home` | 首页聚合（轮播、分区、排行） |
| GET | `/api/videos/search/options` | 搜索筛选项（类型 / 排序 / 时长 / 标签分组） |
| GET | `/api/videos/search` | 搜索（`query` `type` `genre` `tags` 或 `tags[]` 可重复传入、`broad` `sort` `duration` `date` `year` `month` `page`） |
| GET | `/api/videos/{id}` | 视频详情（播放地址、系列、相关推荐） |
| GET | `/api/videos/{id}/comments` | 视频评论 |
| GET | `/api/videos/comments/{id}/replies` | 评论回复 |
| GET | `/api/media/image?url=` | 图片代理（本地磁盘缓存） |
| GET / HEAD | `/api/media/stream?url=` | 视频流转发（透传 `Range`，支持拖动与外部播放器 HEAD 探测；启用访问密码时支持 `exp`+`sig` 签名免登录访问） |
| POST | `/api/media/external-play` | 生成外部播放器短时签名播放地址（`source` 支持 `online` / `local`，可选 `quality`、`ttl_seconds` 60~86400，默认 21600） |
| GET / POST | `/api/downloads` `/api/downloads/start` `/api/downloads/action` | 下载任务列表 / 创建 / 操作（`pause` `resume` `retry` `delete` `priority_up` `priority_down`） |
| PUT | `/api/downloads/order` | 调整排队中 / 已暂停任务的队列顺序（拖动排序） |
| GET | `/api/downloads/power` | 全部完成收尾动作状态（配置、是否有倒计时、剩余秒数） |
| POST | `/api/downloads/power/cancel` | 取消即将执行的自动关机 / 休眠 |
| POST | `/api/downloads/start-batch` | 批量创建下载任务（系列 / 播放列表一键下载，自动去重） |
| POST | `/api/downloads/batch` | 批量操作：`pause_all` / `resume_all` / `clear_completed` |
| WS | `/api/remote/host` | 桌面配对、播放器状态上报与接收控制指令，启用访问保护时需要登录 |
| WS | `/api/remote/control` | 手机通过首帧提交一次性凭据，交换控制指令与播放状态 |
| WS | `/api/downloads/ws` | 下载进度与收尾事件实时推送（`snapshot` / `download` / `removed` / `all_completed` / `power` / `power_cancelled` / `power_executed`） |
| GET / POST | `/api/playlists` | 播放列表列表（含封面与计数）/ 新建 |
| GET / PUT / DELETE | `/api/playlists/{id}` | 合集详情 / 修改名称与简介 / 删除 |
| POST / DELETE | `/api/playlists/{id}/items(/{video_id})` | 加入作品（重复加入只刷新快照）/ 移出作品 |
| PUT | `/api/playlists/{id}/order` | 调整合集内作品顺序 |
| POST | `/api/downloads/folder/{id}` | 本机同源页面打开已完成任务的所在目录 |
| GET / HEAD | `/api/downloads/file/{id}` | 播放已下载文件（支持 `Range` / `HEAD`；支持签名免登录访问） |
| GET / PUT / DELETE | `/api/library/favorites`、`/watch-later`、`/history`、`/status/{id}` | 收藏 / 稍后观看 / 观看历史 |
| POST | `/api/library/history/batch-delete` | 批量删除观看历史（`{"video_ids": [...]}`） |
| GET / PUT | `/api/settings` | 读取 / 更新配置（含 `speed_schedule_enabled`、`speed_schedule`、Webhook 与收尾动作字段，热生效并持久化） |
| POST | `/api/settings/pick-directory` | 本机同源页面调用系统文件夹选择器，返回路径或取消时的 `null`。提交设置后才生效。 |
| POST | `/api/settings/test-upstream` `/test-proxy` `/test-webhook` `/clear-cache` | 上游 / 代理连通性测试、发送测试 Webhook 通知、缓存清理 |
| GET | `/api/backup/info` | 备份概览：各类数据量、上次导出 / 导入时间、数据库大小与路径 |
| GET | `/api/backup/export?include_settings=` | 导出备份 JSON 下载（不含设置时仅资料库与播放列表） |
| GET | `/api/backup/database` | 下载 SQLite 一致性快照（`.sqlite3`） |
| POST | `/api/backup/import` | 导入备份：`{"mode": "merge" \| "replace", "import_settings": false, "backup": {...}}`，返回导入 / 跳过计数 |
| GET | `/api/maintenance/report` | 数据体检报告（问题计数、可释放空间、占用概览、示例条目、上次清理时间） |
| POST | `/api/maintenance/cleanup` | 按动作清理：`{"actions": ["missing_download_records","temp_files","unused_image_cache","orphan_playlist_items","broken_records","orphan_files"]}`，返回各动作移除数量、释放空间与最新报告 |
| GET / POST | `/api/schedules` | 计划任务列表 / 新建（`name`、`action`=`backup`\|`health_cleanup`\|`cache_cleanup`、`trigger`=`daily`\|`interval`、`time`、`interval_minutes`、`enabled`、`backup_keep`、`backup_include_settings`） |
| PUT / DELETE | `/api/schedules/{id}` | 修改计划任务（改时间 / 开关 / 名称 / 保留份数，重新计算下次运行）/ 删除任务 |
| POST | `/api/schedules/{id}/run` | 立即执行任务（来源记为 `manual`），返回 `success`、`message`、更新后的任务与本次执行记录 `run`（含耗时、告警是否发送与原因） |
| GET / DELETE | `/api/schedules/runs` | 执行历史：支持 `job_id`、`status`=`success`\|`failed`、`limit`（1~100）、`offset` 查询，返回 `items`、`total` 与全局 `summary`；DELETE 清空全部或按 `job_id` 清空 |
| GET | `/api/schedules/backups` | 本地备份归档列表（文件名、大小、时间） |
| GET / DELETE | `/api/schedules/backups/{name}` | 下载 / 删除本地备份归档（文件名严格校验） |

完整参数与响应模型见 `/api/docs`。

## 🧪 测试

开发前请阅读 [智能体开发规范](AGENTS.md)。改造内容、验证证据和已知限制见 [代码审阅报告](docs/code-review.md)。

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

- 后端测试覆盖会话与来源校验、遥控配对、数据库迁移、媒体代理、搜索解析、播放列表、下载恢复、计划任务、通知及备份恢复。测试默认使用模拟服务与临时目录。
- 在 `frontend/` 执行 `npm test` 和 `npm run build`，检查搜索、播放、栏目、下载同步及每日更新检测，并完成类型检查与生产构建。
- 安装包构建、签名、校验和发布步骤见 [发布手册](docs/releasing.md)。

## ❓ 常见问题

**Q：首页加载失败、出现 HTTP 502 或提示上游站点不可达？**

先确认运行服务的设备能访问上游。无法直连时，请使用科学上网工具或按[网络代理图解](#网络代理)配置代理。若代理测试通过但仍报错，请在「系统设置 → 上游访问」测试站点连通性。HTTP 502 也可能源于上游服务异常或站点验证。

**Q：如何在外网安全访问？**  
在 `.env`（或 Docker 环境变量）设置 `ACCESS_PASSWORD=你的密码` 并重启服务。之后打开页面会先进入访问密码登录页，接口、视频流代理、下载文件与 WebSocket 都要求已登录；登录状态以 HttpOnly Cookie 保持 30 天，可在设置页「访问保护」卡片一键退出。修改密码后旧登录自动失效。公网部署建议再套一层 HTTPS 反向代理。

**Q：播到一半断线、或者下载中途断网怎么办？**  
播放器遇到某档清晰度加载失败会自动降级到下一档并提示，全部失败时显示「重试播放」浮层；下载在单连接与分段下载内部都会自动重试，并从已写入的位置续传，任务级失败可在下载页点「重试」。服务器重启后未完成任务会自动恢复。

**Q：想一次下载整个系列 / 管理很多任务？**  
视频详情页系列作品右侧点「下载本系列」选择清晰度，即可把整个系列批量加入队列；下载页支持「全部暂停 / 全部继续 / 清理已完成」，顶部会显示下载目录占用与磁盘剩余空间。

**Q：播放列表（合集）怎么用？**  
在「收藏库 → 播放列表」点「新建播放列表」，或者直接在视频详情页点「加入播放列表」，下拉里也能现场新建并加入当前作品。每个作品可加入多个合集；合集详情页支持上移 / 下移排序、移出条目、编辑名称与简介、删除合集（只删合集关系，不动视频与下载文件）。点「播放全部」后，播放器会按列表顺序自动连播下一部（浮层提示「播放列表 · 下一部」）；「下载全部」选择清晰度即可整单加入队列。

**Q：下载任务很多，怎样让某个先下？**  
下载页「下载队列」面板列出所有排队中 / 已暂停的任务：直接**拖动行**（桌面端）或点行尾 ↑ / ↓ 按钮（触屏也可用）调整顺序（同优先级内生效，跨优先级请先用优先级 ↑ / ↓ 提高或降低）；调度器总是先取高优先级，同优先级按队列顺序、再按创建时间调度。正在下载的任务不会被抢占，可以先暂停再调序，恢复后即按新队列顺序排队。优先级与队列顺序都会持久化，重启后仍生效。

**Q：怎样让下载在夜间或白天自动限速？**  
在「设置 → 下载设置」开启「按时段自动限速」，点「添加时段」设置开始 / 结束时间与限速值（KB/s）。例如 `22:00–08:00` 限速 `256`，跨午夜时段会自动识别；某时段填 `0` 表示该时段不限速，未命中任何时段时回退到全局限速。保存后立即生效并写入 `.env`（重启仍生效）；设置页会显示当前命中的时段、生效限速与服务器时间，下载页顶部也会显示当前生效限速。注意时段按**服务器本地时间**计算。

**Q：观看历史太多怎么整理？**  
「收藏库 → 观看历史」支持按标题关键词搜索、按「全部 / 观看中 / 已看完」筛选（带数量），勾选单条或「全选当前筛选结果」后点「删除所选」批量删除；仍可单条移除或「清空历史」。搜索与筛选只影响当前显示，不会动到数据。

**Q：下载完成时怎么提醒我？能在全部下完后自动关机吗？**  
在「设置 → 通知与收尾」里可以同时开启两种提醒：① **浏览器桌面通知**：开启开关并授权后，标签页在后台或窗口未聚焦时会弹出系统通知（需 localhost 或 HTTPS，且浏览器与系统允许通知）；② **Webhook**：填写地址、选择消息格式与要推送的事件（任务完成 / 任务失败 / 全部完成 / 计划失败告警），点「测试 Webhook」即可验证。通用 JSON 载荷包含 `event`、`title`、`message`、`timestamp` 及视频 ID / 标题 / 清晰度 / 文件大小等字段；计划任务失败事件的 `event` 为 `schedule_failed`，另带任务 ID / 名称 / 动作 / 来源、执行记录 ID、连续失败次数与错误摘要；请求头统一带 `X-Hanime1-Event`；钉钉 / 企业微信 / 飞书机器人使用各自 text 消息格式（开启关键词校验时把关键词设为 `Hanime1Server`）。  
「全部下载完成后」可选择 `休眠` 或 `关机` 并设置执行前倒计时（默认 60 秒）：只有当所有残留任务都**成功完成**时才会触发（存在失败 / 暂停任务不会触发）；倒计时期间任意页面顶部会出现黄色横幅，显示剩余秒数并可一键「取消自动关机 / 休眠」。可先在 `.env` 设置 `POWER_ACTION_DRY_RUN=true` 试跑（只写日志不真正执行）。注意：Windows / Linux / macOS 命令已适配，Linux 下 `systemctl` 可能需要相应权限；**Docker 容器内通常无法直接休眠 / 关机宿主机**，请用 Webhook 通知或改用宿主机部署。

**Q：换机器 / 重建容器时怎样迁移我的收藏、播放列表和设置？**  
在「设置 → 备份与迁移」点「导出备份（JSON）」即可下载备份文件；默认勾选「导出时包含设置」（站点地址、抓取模式、代理、限速时段、Webhook 等；**不包含访问密码与目录路径**）。到新环境部署好后，打开同一卡片点「选择备份文件导入」，先预览各类数量，再选择导入方式：
- **合并（推荐）**：只补充当前不存在的条目，已有收藏、观看进度与合集保持不变；同名合集会把备份里缺少的作品按顺序追加到末尾；适合合并多台设备的数据。
- **覆盖当前数据**：先清空当前收藏、稍后观看、观看历史与播放列表，再写入备份内容；适合整机恢复。导入前会二次确认。

导入时可勾选「同时导入备份中的设置」，保存后会热生效并写入新环境 `.env`（密码与路径不会变）。备份 JSON 不包含下载任务记录和已下载的视频文件，迁移后请手动复制 `downloads/` 目录；若需要完整整库迁移或排错，可点「下载数据库快照（.sqlite3）」，它通过 `VACUUM INTO` 导出一致的数据库文件（恢复时请停服后替换 `data/app.db`）。无效或重复条目会被跳过并在结果里显示数量，不会中断导入。

**Q：怎么定时自动备份、清理？**  
进入「设置 → 定时计划任务」点「新建计划」：选择动作（备份 / 体检清理 / 缓存清理）、触发方式（每天 HH:MM 或固定间隔 15~10080 分钟）、任务名称；备份动作可设保留份数（1~30）与是否包含设置。创建后可随时用每行的开关暂停 / 恢复、点「立即执行」立刻跑一次、或删除任务。计划由服务端调度（按**服务器本地时间**，每 15 秒检查一次到期任务），关闭浏览器或重启服务后仍会按持久化计划继续运行；停机期间错过的任务在启动后只补跑一次。  
「备份」动作会把 JSON 备份保存到服务器的 `data/backups/` 目录（同时刷新最近导出时间），并在下方「本地备份归档」列出，可直接下载或删除；超出保留份数的旧归档会自动清理（同一秒内多次执行也会生成递增后缀，避免覆盖或排序错乱）。这些归档就是「备份与迁移」使用的 JSON 格式，下载后可在新环境导入。  
「体检清理」只执行数据体检的安全清理项（失效记录、临时残留、未引用图片缓存、孤儿合集条目、损坏记录），不会删除未关联文件或已下载视频；「缓存清理」会清空视频内存缓存与全部图片缓存（之后浏览自动重新缓存）。  
每次手动或定时执行都会进入「执行历史」：显示任务名、动作、触发来源（手动 / 定时）、成功 / 失败、耗时与结果消息，可按「全部 / 仅失败 / 成功」筛选、分页加载更多，也可一键清空历史（只清记录，不影响计划任务与备份归档；历史最多保留最近 500 条，删除任务后其历史仍保留）。失败记录会标记**已告警**或**未告警**并注明原因（例如 Webhook 未启用 / 未订阅该事件 / 请求失败）：在「通知与收尾」中启用 Webhook 并勾选「计划失败告警」，任务失败时就会推送 `schedule_failed`（同一任务连续失败会在消息里注明次数，成功后重新计数）。接口失败消息只保留原因，不会把服务器绝对路径写进界面或告警。

**Q：数据体检会误删我的文件吗？**  
不会。体检只读取数据库、下载目录和图片缓存；点「一键清理安全项」只会删除：已完成但本地文件已丢失的下载记录（只删数据库记录，不删任何文件）、临时残留文件（`.tmp` / `.part` / `.crdownload` / `.download`）、未被资料库引用的图片缓存（下次浏览会重新缓存）、所属合集已不存在的条目与损坏的记录。**不会删除已下载的视频**，正在下载 / 已暂停任务的引用文件也会被识别并保护；若失效任务仍在运行中的下载管理器里，清理会同步从前端下载列表移除。  
下载目录里**不被任何下载任务引用**的文件（例如你手动复制进去的视频）会单独列为「未关联文件」，不会包含在「一键清理安全项」里，需要点独立的红色按钮并再次确认后才会删除；删除后会回收空子目录（保留 `downloads/` 本身）。清理后卡片会刷新「上次清理」时间，某项显示「无异常」表示当前没有对应问题。

**Q：怎么加载外挂字幕、自动跳过片头片尾、用键盘控制播放？**  
在详情页播放器左上角或播放器下方工具条点「字幕与样式」（快捷键 `S`）：支持**多选本地字幕文件**（`.srt` / `.vtt` / `.ass` / `.ssa`，单文件 ≤ 8MB）或粘贴**字幕链接**加载（链接方式需目标支持 CORS 跨域；跨域受限时把文件下载到本地加载即可）。可一次加载多条字幕切换，`C` 键在「关闭 → 各字幕轨」之间循环。字号、颜色、底色、底部位置与描边会自动记忆（`localStorage`）；**字幕文件本身只在本次页面会话保留**，刷新或换集后需重新选择文件（因为不同集的字幕通常不同）。  
点「片头片尾跳过」（快捷键 `I`）可设片头结束秒数、片尾提前秒数（填 0 关闭对应端点），也可播放时直接点「取当前进度 / 取当前剩余」。保存范围可选**本片**或**本系列**；**本片规则优先于系列规则**，清除本片规则后自动回退到继承系列规则。自动跳过片尾后会直接衔接原有的「下一集连播」倒计时。若临时想看片头，点面板里的「重看片头」即可在本次播放从头观看而不再被自动跳过。  
**跳转与全屏**　点播放器下方「步长与跳过」或按 `I`，可把快进和快退设为 1–600 的整数秒，回车或移开焦点后自动保存在当前设备。按 `F`、双击画面或点右下角全屏按钮进入全屏，按 `F` 再次切换。Windows 新版桌面端同步隐藏窗口标题栏和任务栏，切集时保持全屏。画面按原比例完整显示，比例不同时会留黑边。

常用快捷键：`Space` / `K` 播放暂停，`J` `←` 快退、`L` `→` 快进（默认 5 秒），`0`–`9` 跳转 0%–90%，`,` `.` 微调 0.1 秒，`M` 静音，`↑` `↓` 音量，`F` 全屏，`N` 下一集 / 下一部，`P` 上一集 / 上一部，`C` 切字幕，`S` 字幕面板，`I` 跳过面板，`U` 连播设置与播放队列，`[` `]`（或 `-` `=`）倍速，`?` / `H` 打开快捷键说明，`Esc` 关闭面板。焦点在输入框或按 Ctrl / Cmd / Alt 组合键时快捷键自动让位。

**Q：怎么用 PotPlayer / VLC / MPV 播放？点「外部播放」没反应或提示文件不存在怎么办？**  
在详情页「下载」旁的「外部播放」面板中选择清晰度与起播位置（默认取当前播放进度）：  
1. **一键调起**：PotPlayer 官方安装默认注册 `potplayer://` 协议可直接调起；VLC 默认安装可能未注册 `vlc://` 协议（Mac 上部分版本支持），首次点击浏览器会询问「是否打开外部应用」，请点允许。  
2. **最通用（推荐零配置兜底）**：点「下载 .m3u 列表」得到播放列表文件，双击即可用系统默认播放器（PotPlayer / VLC / MPV）打开，文件里还带有 VLC 的 `start-time` 起播标签；或者把「复制播放地址」得到的链接粘贴到播放器「打开网络串流 / URL」里（也可直接放进手机 nPlayer / Infuse 播放——只要手机能访问这台服务器）。  
3. **MPV / 精确起播**：在面板里切到 `MPV` / `VLC` / `PotPlayer` 命令行标签点「复制命令」，粘贴到终端（Windows 可 `Win+R` 运行）执行即可，命令会自动带上当前进度（如 `mpv --start=...` / `vlc --start-time=...` / `/seek=HH:MM:SS.mmm`）；PotPlayer 命令里的安装路径默认 `C:\Program Files\DAUM\PotPlayer\PotPlayerMini64.exe`，不同路径可自行替换。  
4. **访问密码**：启用 `ACCESS_PASSWORD` 后，面板生成的签名地址自动附带免登录凭证（默认 6 小时有效），外部播放器不需要浏览器 Cookie 就能拉流和拖动进度；修改访问密码会让旧签名立即失效。  
5. **Chrome 130+ 提示找不到文件**：新版 Chrome 内核会把自定义协议里的 `http://` 显示成 `http//`，最新版 PotPlayer 已兼容；若旧版 PotPlayer 报「文件不存在或被锁定」，升级到最新版 PotPlayer 或直接改用 `.m3u` / 命令行即可。

**Q：怎么调整连播开关、循环模式，或者跳过已经看过的剧集？**  
在播放器左上角点「连播」（快捷键 `U`，全屏可用），或在详情页播放器下方的「连播与队列 / 队列卡片」里调整，偏好保存在本机浏览器并跨标签页同步：  
- **自动连播**：关闭后播完不会自动跳走，而是弹出静态待播卡片（可点「立即播放」或临时「开启倒计时连播」）。  
- **模式**：**顺序播放**（最后一部播完停止）、**列表循环**（末尾回到开头，手动切集也可首尾循环）、**单集循环**（播完立即重播本片，手动切集仍可切走）、**随机连播**（随机挑选其他作品）。  
- **跳过已看完**：只作用于自动连播与合集页的「播放全部 / 继续播放」，**手动点上一部 / 下一部永远不会跳过已看完作品**，方便回看。判定标准为后端 `finished` 标记或播放进度 ≥92%。  
- 系列作品不带 `?playlist=` 时也自动组成系列队列；带 `?playlist=id` 时优先按自定义播放列表顺序连播。

**Q：如何切换界面语言？**  
顶栏右侧（登录页在右上角）的语言下拉，或「设置 → 界面语言」卡片，可在 **简体中文 / 繁體中文 / English** 之间切换，立即生效（包括按钮、提示、确认弹窗与页面标题），偏好保存在本机浏览器。也可以用 `?lang=en` 或 `?lang=zh-TW` 临时指定。英文 / 繁体界面只翻译界面文案，作品标题、简介、标签、评论等上游内容保持原文（繁体模式会将简体内容逐字转为繁体）。

**Q：能把面板装成 App 吗（PWA）？**  
可以。构建版自带 Web App Manifest 与 Service Worker：桌面 Chrome / Edge 可点地址栏安装图标，或到「系统设置 → 安装与更新 → 安装为应用（PWA）」点「安装到本机」；手机浏览器在菜单里选「添加到主屏幕」。离线时仍能打开界面外壳（缓存的 `index.html` 与静态资源），但接口数据、视频流与下载始终直连服务端、不会被缓存。注意：浏览器只在 `localhost` 或 HTTPS 下注册 Service Worker，通过局域网 `http://IP:8000` 访问时不会启用离线外壳，但其余功能不受影响。

**Q：下载的视频保存在哪里？文件名规则？**  
在首页、搜索、新番和收藏库等页面勾选封面左上角的方框，选择画质并点「批量下载」。同一页的重复作品只创建一次。下载管理页可按标题、系列、文件名或 ID 搜索，搜索时隐藏针对整个队列的批量操作。点击已完成任务的「播放」或封面，从当前项按页面显示顺序连播筛选范围内的已完成文件。「播放全部」从第一部开始。在线详情不可用时仍可播放本地文件。「打开所在目录」可直接定位文件夹。

**临时选播**　在下载页勾选「选播」，或在首页、搜索等页面勾选封面左上角的方框。数字表示播放顺序，取消后重选可排到末尾。点击「按勾选顺序播放」开始连播。下载页仅播放本地文件，其他页面使用在线片源。按 `U` 查看队列或调整本轮模式。临时队列只在当前页面会话保留，刷新、退出登录或开始新队列会使旧队列失效。需长期保存时请使用收藏库的播放列表。

桌面服务默认保存到系统下载目录下的 `Hanime1Server` 文件夹。浏览器单独配置的下载路径无法由网页读取。请从服务器本机通过 `localhost` 或 `127.0.0.1` 进入「设置 → 下载设置」，也可从下载页标题旁直接进入。点击「选择文件夹」选取空目录，或手动填写新目录的绝对路径，再点「保存并生效」。取消选择会保留原输入。Windows 和 macOS 使用系统对话框，Linux 桌面需已安装 Zenity。无桌面环境可手动输入路径。下载任务保留创建时的目录，已有文件无需搬动。体检扫描当前目录，旧任务按各自目录检查文件。环境变量 `DOWNLOAD_DIR` 优先于配置文件，Docker 仍使用挂载目录。系列归档开启时文件放在系列名子目录中。

**Q：停止后端时正在下载的任务会丢失吗？**  
不会。进度每 3 秒落库，退出时也会保存；下次启动自动恢复未完成任务（断点续传）。

**Q：页面显示异常 / 站点改版导致解析失败？**  
解析器集中在 `backend/app/scraper/parsing.py`，对卡片、详情、评论等都有多级回退选择器；若上游结构变化导致字段缺失，在该文件中调整选择器并补充 `backend/tests/fixtures` 的夹具即可。

**Q：想修改站点端口或监听地址？**  
修改 `.env` 中的 `PORT` / `HOST`，或启动时用环境变量覆盖。

## ⚠️ 免责声明

- 本项目与目标站点及其关联方**无任何隶属、合作或授权关系**，仅通过公开页面进行技术性抓取。
- 本项目**不存储、不传播**任何版权内容；缓存与下载文件仅保存在使用者自己的设备上（由使用者主动触发）。
- 所有内容版权归原作者及权利方所有；请遵守所在地区法律法规，仅用于个人学习、研究与技术交流，不得用于任何商业或非法用途。
- 使用本项目产生的一切后果由使用者自行承担。

## 📄 许可证

[MIT](LICENSE)

## 像素电影院网站

[互动手册](https://j1nray.github.io/Hanime1Server/) 的四段正文取自本页 `<!-- tour -->` 与 `<!-- /tour -->` 之间的内容。网站独立构建，使用 Node.js 22 在仓库根目录执行以下命令。

```sh
npm --prefix website ci
npm --prefix website run build
npm --prefix website test
```

浏览器打开 `website/dist/index.html` 体验网站，打开 `website/dist/readme.html` 测试文档互动。测试使用本机 Chrome。首次发布需在仓库的 Pages 设置中选择 GitHub Actions。此后向 `main` 推送 README、网站、文档截图或部署工作流的修改会自动构建并部署，也可手动运行 Hanime1Server Pages。
