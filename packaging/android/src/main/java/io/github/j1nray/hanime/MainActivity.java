package io.github.j1nray.hanime;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.webkit.*;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

public final class MainActivity extends Activity {
    private WebView browser;
    private FrameLayout frame;
    private View video;
    private WebChromeClient.CustomViewCallback exitVideo;
    private ValueCallback<Uri[]> files;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        frame = new FrameLayout(this);
        setContentView(frame);
        frame.setOnApplyWindowInsetsListener((v, insets) -> {
            if (video != null) {
                v.setPadding(0, 0, 0, 0);
                return insets;
            }
            v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        TextView intro = new TextView(this);
        intro.setText("Hanime1Server");
        intro.setGravity(Gravity.CENTER);
        intro.setTextSize(24);
        frame.addView(intro);
        intro.postDelayed(() -> {
            if (!isDestroyed() && browser == null) {
                intro.setText("正在启动本地服务…\n刚更新时可能需要等待约一分钟");
            }
        }, 5000);
        new Thread(() -> {
            try {
                synchronized (Python.class) {
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                }
                String url = Python.getInstance().getModule("embedded")
                        .callAttr("start", getFilesDir().getAbsolutePath(), true).toString();
                runOnUiThread(() -> { if (!isDestroyed()) open(url); });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (!isDestroyed()) new AlertDialog.Builder(this).setTitle("启动失败")
                        .setMessage(e.getMessage()).setPositiveButton(android.R.string.ok, (d, i) -> finish()).show();
                });
            }
        }, "local-server").start();
    }

    private void open(String home) {
        browser = new WebView(this);
        frame.removeAllViews();
        frame.addView(browser);
        WebSettings settings = browser.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        browser.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                if (uri.toString().startsWith(home)) return false;
                if (request.isForMainFrame() && "https".equals(uri.getScheme())) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
                    catch (ActivityNotFoundException e) { Toast.makeText(MainActivity.this, "请安装浏览器", Toast.LENGTH_SHORT).show(); }
                }
                return true;
            }
        });
        browser.setWebChromeClient(new WebChromeClient() {
            @Override public void onShowCustomView(View view, CustomViewCallback cb) {
                if (video != null) {
                    cb.onCustomViewHidden();
                    return;
                }
                video = view;
                exitVideo = cb;
                frame.addView(view);
                browser.setVisibility(View.GONE);
                frame.setPadding(0, 0, 0, 0);
                frame.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
            }
            @Override public void onHideCustomView() { leaveVideo(); }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (files != null) files.onReceiveValue(null);
                files = cb;
                try {
                    startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*")
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE), 1);
                } catch (ActivityNotFoundException e) { files = null; return false; }
                return true;
            }
        });
        browser.setDownloadListener((url, agent, disposition, mime, size) -> {
            if (!url.startsWith(home)) return;
            DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url))
                .setTitle(URLUtil.guessFileName(url, disposition, mime))
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            String cookie = CookieManager.getInstance().getCookie(home);
            if (cookie != null) req.addRequestHeader("Cookie", cookie);
            getSystemService(DownloadManager.class).enqueue(req);
        });
        browser.loadUrl(home);
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code != 1 || files == null) return;
        if (result == RESULT_OK && data != null && data.getClipData() != null) {
            Uri[] list = new Uri[data.getClipData().getItemCount()];
            for (int i = 0; i < list.length; i++) list[i] = data.getClipData().getItemAt(i).getUri();
            files.onReceiveValue(list);
        } else files.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
        files = null;
    }

    private void leaveVideo() {
        if (video == null) return;
        frame.removeView(video);
        video = null;
        frame.setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
        frame.requestApplyInsets();
        browser.setVisibility(View.VISIBLE);
        exitVideo.onCustomViewHidden();
    }

    @Override public void onBackPressed() {
        if (video != null) leaveVideo();
        else if (browser != null && browser.canGoBack()) browser.goBack();
        else super.onBackPressed();
    }

    @Override protected void onPause() {
        if (browser != null) browser.onPause();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        if (browser != null) browser.onResume();
    }

    @Override protected void onDestroy() {
        if (files != null) files.onReceiveValue(null);
        frame.removeAllViews();
        if (browser != null) browser.destroy();
        super.onDestroy();
    }
}
