package ru.jarvis.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import org.json.JSONObject

/** Окно Джарвиса: тот же интерфейс, что на ПК (desktop/ui_naru), в WebView. Вся логика в JarvisService. */
class MainActivity : Activity() {

    private lateinit var web: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        window.statusBarColor = Color.parseColor("#0b0e1a")
        web = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#0b0e1a"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = true
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) {
                    // подтянуть текущее состояние реактора и настройки
                    val (st, tx) = UiBus.lastState
                    UiBus.state(st, tx)
                }
            }
            addJavascriptInterface(Native(), "JarvisNative")
        }
        setContentView(web)
        android.webkit.WebView.setWebContentsDebuggingEnabled(true)   // chrome://inspect для замеров FPS
        UiBus.sink = { js -> runOnUiThread { web.evaluateJavascript(js, null) } }
        web.loadUrl("file:///android_asset/ui/index.html")
        ensureService()
    }

    // окно скрыто: не крутить реактор зря (экономит батарею), при возврате показать актуальное состояние
    override fun onPause() { super.onPause(); web.onPause() }
    override fun onResume() {
        super.onResume(); web.onResume()
        val (st, tx) = UiBus.lastState; UiBus.state(st, tx)
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        // самопроверка: am start -n ru.jarvis.app/.MainActivity --es wav /sdcard/Download/t1.wav [--ez run true]
        intent?.getStringExtra("wav")?.let { JarvisService.instance?.runWavTest(it, intent.getBooleanExtra("run", false)) }
    }

    private fun ensureService() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 1)
            return
        }
        val i = Intent(this, JarvisService::class.java)
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(i) else startService(i)
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        if (res.isNotEmpty() && res[0] == PackageManager.PERMISSION_GRANTED) ensureService()
        else UiBus.state("ERROR", "нужен доступ к микрофону")
    }

    override fun onBackPressed() {
        // «НАЗАД» закрывает панель команд, иначе сворачиваем (Джарвис продолжает слушать)
        web.evaluateJavascript("(function(){var o=document.body.classList.contains('show-cmds');" +
            "document.body.classList.remove('show-cmds');return o;})()") { r ->
            if (r != "true") moveTaskToBack(true)
        }
    }

    override fun onDestroy() {
        UiBus.sink = null
        super.onDestroy()
    }

    /** То, что script.js вызывает вместо QWebChannel (см. ui_extra/android_bridge.js). */
    inner class Native {
        @JavascriptInterface fun sendCommand(text: String) {
            JarvisService.instance?.submit(text, "app")
                ?: UiBus.event("app", text, "Служба Джарвиса не запущена")
        }
        @JavascriptInterface fun listenNow() {}
        @JavascriptInterface fun getCommands(): String = Core.commandsJson()
        @JavascriptInterface fun getSettings(): String = Prefs.json(this@MainActivity)
        @JavascriptInterface fun setSetting(key: String, valueJson: String) {
            val v = valueJson.trim() == "true"
            if (key == "mic_muted" || key == "silent") Prefs.set(this@MainActivity, key, v)
            if (key == "mic_muted") JarvisService.instance?.setMuted(v)
            UiBus.setting(key, valueJson)
        }
    }
}
