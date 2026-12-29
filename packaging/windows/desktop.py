import ctypes
import os
import sys
import tempfile
from urllib.request import urlopen
from pathlib import Path

import embedded
import webview


def bind_fullscreen(window):
    # WebView2 仅扩展网页内容，宿主窗口必须同步进入和退出无边框模式。
    form = window.native

    previous_state = None

    def sync(core, _):
        nonlocal previous_state
        if core.ContainsFullScreenElement == form.is_fullscreen:
            return
        if core.ContainsFullScreenElement:
            if not str(core.Source).startswith(window.original_url):
                return
            # pywebview 会在调整大小时覆盖 old_state，最大化窗口还需单独保存还原尺寸。
            previous_state = form.WindowState
            bounds = form.RestoreBounds if str(previous_state) == 'Maximized' else form.Bounds
            form.toggle_fullscreen()
            form.old_size = bounds.Size
            form.old_location = bounds.Location
        else:
            form.toggle_fullscreen()
            form.WindowState = previous_state

    def ready(view, event):
        if event.IsSuccess:
            view.CoreWebView2.ContainsFullScreenElementChanged += sync

    form.webview.CoreWebView2InitializationCompleted += ready


def run(profile: Path, smoke=False):
    ok = False

    def verify():
        nonlocal ok
        try:
            if window.events.loaded.wait(30):
                with urlopen(url + "api/system/health", timeout=5) as response:
                    ok = response.status == 200 and window.evaluate_js("!!document.querySelector('#app .app-shell')")
        finally:
            window.destroy()

    try:
        url = embedded.start(str(profile))
        webview.settings["ALLOW_DOWNLOADS"] = True
        window = webview.create_window(
            "Hanime1Server", url, width=1360, height=860, min_size=(390, 500), hidden=smoke,
            background_color="#100E18", text_select=True,
        )
        window.events.before_show += bind_fullscreen
        webview.start(verify if smoke else None, gui="edgechromium", private_mode=False, storage_path=str(profile / "WebView"))
        if smoke and not ok:
            raise SystemExit(2)
    except Exception as exc:
        if smoke:
            raise SystemExit(1) from exc
        ctypes.windll.user32.MessageBoxW(None, f"启动失败，请检查程序是否已运行及 WebView2 是否安装。\n{exc}",
                                        "Hanime1Server", 16)
    finally:
        embedded.stop()


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            os.environ.update(PORT="17931", HOST="127.0.0.1", BASE_URL="http://127.0.0.1:1",
                              NO_PROXY="127.0.0.1", DOWNLOAD_DIR=folder + "/downloads", POWER_ACTION_DRY_RUN="true")
            run(Path(folder), smoke=True)
    else:
        run(Path(os.environ["LOCALAPPDATA"]) / "Hanime1Server")
