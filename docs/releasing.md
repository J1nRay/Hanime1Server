# 构建与发布

从仓库根目录运行命令。使用 Node.js 22、Python 3.13 和 PowerShell 7。构建输出位于 `release/`，不提交到 Git。

## 版本与前置检查

1. 更新 `frontend/package.json` 和锁文件、`backend/app/config.py` 的默认版本及 `CHANGELOG.md`。正式版使用三段式数字，Git 标签为 `v主.次.修订`，次版本和修订号小于 1000。Android 版本码按主版本乘一百万、次版本乘一千、再加修订号计算。
2. 在专用环境执行 [开发规范](../AGENTS.md) 中的测试，确认没有使用生产配置或数据。构建前端后再打包两端。
3. 更新检测使用 GitHub 的正式 Release，固定读取 `J1nRay/Hanime1Server` 的最新正式版。派生项目须同步修改仓库名和下载链接。

```powershell
Push-Location frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
Pop-Location
```

## Windows x64

使用 x64 Python、NSIS 3 和 WebView2。以下路径按本机安装位置调整。先完全退出旧版再安装新版。

```powershell
py -3.13 -m venv packaging/windows/.venv
$python = (Resolve-Path packaging/windows/.venv/Scripts/python.exe).Path
& $python -m pip install -r packaging/windows/requirements.txt
./packaging/windows/build.ps1 -Python $python -MakeNSIS 'C:\Program Files (x86)\NSIS\makensis.exe'
$app = (Resolve-Path packaging/windows/build/dist/Hanime1Server/Hanime1Server.exe).Path
$p = Start-Process -FilePath $app -ArgumentList '--self-test' -WindowStyle Hidden -PassThru -Wait
if ($p.ExitCode) { throw "Windows self-test failed" }
```

自检使用临时目录、隐藏窗口和独立端口 17931，确认内置服务及 Vue 页面可加载。安装程序按当前用户安装，卸载保留应用数据。首次发布未使用 Windows 代码签名证书。

## Android

准备 JDK 21、Gradle 8.11.1、Android SDK Platform 35 和 Build Tools 35.0.0，设置 `JAVA_HOME`、`ANDROID_HOME` 并把 Gradle 加到 PATH。Gradle 通过 Chaquopy 打包 Python 3.13、后端和已构建的前端，使用 PyPI、Chaquopy 和 Flet 的 Android 依赖源。

```powershell
$env:PYTHON_BUILD = (Resolve-Path backend/.venv/Scripts/python.exe).Path
gradle -p packaging/android assembleRelease
if ($LASTEXITCODE) { throw 'APK build failed' }
./packaging/android/sign.ps1
```

签名材料位于当前 Windows 用户的 `%LOCALAPPDATA%\Hanime1ServerSigning`。只有创建全新应用时才执行一次 `sign.ps1 -NewKey`。同一应用升级须复用原密钥，脚本会校验签名和对齐。证书 SHA-256 指纹为 `1e08fac4e488d09c9a551677979fb9d71d8634bce69f4b8971fa22cee4dccf1f`。

`android.p12` 的口令由 Windows 用户级 DPAPI 保护，`android.dpapi` 不能作为跨机器恢复凭证。应在原账户可用时将密钥和可恢复的口令分别备份到受控的离线位置。切勿上传签名材料或把口令写入日志。丢失原签名身份将无法直接覆盖安装。

## 发布核对

- 用本次构建的前端和隔离演示数据刷新 README 预览图，按版本存入 `docs/screenshots/`。检查窄屏布局、设置入口和网络代理说明，避免暴露本机路径、观看记录、凭据或配对二维码。
- 核对 Git 目标与版本，检查待发布快照中没有历史数据、配置、密钥、构建缓存及个人路径。首次发布使用独立的公开快照，原本机提交历史保持私有。后续发布以远端 main 为父提交，检查远端是否存在新增改动，不能强推覆盖。
- 对本次 EXE、APK 计算 SHA-256 并写入 `SHA256SUMS.txt`，不要捎带以前的安装包。用对应版本的更新记录创建草稿 Release，指定已核对的标签。
- 确认两个文件名、版本、大小和摘要，发布后核对 GitHub 最新正式版 API 的标签与下载地址。发布说明中注明测试平台和已知限制。
