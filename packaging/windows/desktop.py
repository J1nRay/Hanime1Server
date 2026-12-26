import ctypes
import os
import sys
import tempfile
from urllib.request import urlopen
from pathlib import Path

import embedded
import webview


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
