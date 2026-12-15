package ru.jarvis.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import org.json.JSONObject
import java.util.Locale
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger

/** События сервиса -> интерфейс (WebView). MainActivity подставляет sink, пока окно открыто. */
object UiBus {
    @Volatile var sink: ((String) -> Unit)? = null
    @Volatile var lastState: Pair<String, String> = "IDLE" to ""

    private fun js(code: String) { sink?.invoke(code) }
    fun state(state: String, text: String = "") {
        lastState = state to text
        js("if(window.onState)onState(${JSONObject.quote(state)},${JSONObject.quote(text)});")
    }
    fun event(source: String, text: String, response: String) =
        js("if(window.onCoreEvent)onCoreEvent(${JSONObject.quote(source)},${JSONObject.quote(text)},${JSONObject.quote(response)});")
    fun setting(key: String, valueJson: String) =
        js("if(window.onSetting)onSetting(${JSONObject.quote(key)},$valueJson);")
}

object Prefs {
    private fun sp(c: Context) = c.getSharedPreferences("jarvis", Context.MODE_PRIVATE)
    fun get(c: Context, key: String) = sp(c).getBoolean(key, false)
    fun set(c: Context, key: String, v: Boolean) = sp(c).edit().putBoolean(key, v).apply()
    fun json(c: Context) = JSONObject()
        .put("mic_muted", get(c, "mic_muted")).put("silent", get(c, "silent"))
        .put("floating_icon", false).toString()
}

/**
 * Джарвис слушает всегда: foreground-сервис, микрофон -> VAD (отрезает фразы) -> GigaAM -> слово «Джарвис»
 * -> команда: сначала команды телефона (PhoneControl), потом ядро в Termux -> озвучка.
 */
class JarvisService : Service(), TextToSpeech.OnInitListener {

    companion object {
        @Volatile var instance: JarvisService? = null
        private const val RATE = 16000
        private const val FRAME = 480                    // 30 мс
        private const val GATE_SAMPLES = 16000 * 16 / 10      // 1,6 с: окно проверки слова «Джарвис»
        private const val ARM_MS = 8000L                 // после одного «Джарвис» ждём команду столько
        private const val MIN_VOICED = 8                 // минимум кадров речи (0,24 с), иначе это щелчок
        private const val END_SILENCE = 22               // конец фразы: ~0,66 с тишины
        private const val MAX_FRAMES = 400               // не дольше 12 с
        private const val PREROLL = 10                   // кадры до начала речи (0,3 с)
    }

    private val main = Handler(Looper.getMainLooper())
    // распознавание — фоновым приоритетом: интерфейс (реактор) важнее, чем скорость расшифровки
    private val infer = Executors.newSingleThreadExecutor { r ->
        Thread {
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND)
            r.run()
        }.also { it.name = "jarvis-infer" }
    }
    private val queued = AtomicInteger(0)
    private var gigaam: Gigaam? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var wake: PowerManager.WakeLock? = null
    private lateinit var control: PhoneControl
    @Volatile private var micThread: Thread? = null
    @Volatile private var running = false
    @Volatile private var armedUntil = 0L
    @Volatile private var speaking = false
    @Volatile private var stateName = "IDLE"

    override fun onBind(i: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        instance = this
        control = PhoneControl(this)
        startForeground(1, notification())
        wake = (getSystemService(POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "jarvis:listen").also { it.acquire() }
        tts = TextToSpeech(this, this)
        Thread { loadModelAndListen() }.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // самопроверка без голоса: am startservice -n ru.jarvis.app/.JarvisService --es wav /sdcard/Download/t.wav [--ez run true]
        return START_STICKY
    }

    fun runWavTest(path: String, run: Boolean) {
        infer.execute {
            try {
                val b = java.io.File(path).readBytes()
                var p = 12
                while (p + 8 <= b.size && String(b, p, 4, Charsets.US_ASCII) != "data")
                    p += 8 + java.nio.ByteBuffer.wrap(b, p + 4, 4).order(java.nio.ByteOrder.LITTLE_ENDIAN).int
                val start = p + 8
                val pcm = ShortArray((b.size - start) / 2) { i ->
                    ((b[start + 2 * i + 1].toInt() shl 8) or (b[start + 2 * i].toInt() and 0xFF)).toShort()
                }
                var g = gigaam; var tries = 0
                while (g == null && tries++ < 60) { Thread.sleep(1000); g = gigaam }
                val t0 = System.currentTimeMillis()
                val text = g?.recognize(pcm).orEmpty()
                android.util.Log.i("Jarvis", "WAVTEST %d мс (%.1f с звука): %s".format(
                    System.currentTimeMillis() - t0, pcm.size / 16000.0, text))
                if (run && text.isNotBlank()) onUtterance(text)
            } catch (e: Throwable) { android.util.Log.e("Jarvis", "WAVTEST", e) }
        }
    }

    private fun notification(): Notification {
        val chan = "jarvis_listen"
        if (Build.VERSION.SDK_INT >= 26) {
            (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(
                NotificationChannel(chan, "Джарвис слушает", NotificationManager.IMPORTANCE_LOW))
        }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 23) PendingIntent.FLAG_IMMUTABLE else 0))
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, chan) else Notification.Builder(this)
        return b.setContentTitle("Джарвис").setContentText("Слушаю: скажи «Джарвис ...»")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now).setContentIntent(open).setOngoing(true).build()
    }

    // ---------- модель и микрофон ----------
    private fun loadModelAndListen() {
        try {
            // потоки ONNX Runtime наследуют приоритет создающего потока
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND)
            UiBus.state("THINKING", "загружаю GigaAM")
            val t0 = System.currentTimeMillis()
            gigaam = Gigaam(this)
            android.util.Log.i("Jarvis", "GigaAM загружен за ${System.currentTimeMillis() - t0} мс")
            setState("IDLE")
            if (!Prefs.get(this, "mic_muted")) startMic()
        } catch (e: Throwable) {
            android.util.Log.e("Jarvis", "GigaAM", e)
            UiBus.state("ERROR", "GigaAM: ${e.message}")
        }
    }

    @Synchronized private fun startMic() {
        if (running || gigaam == null) return
        running = true
        micThread = Thread { micLoop() }.also { it.name = "jarvis-mic"; it.start() }
    }

    @Synchronized private fun stopMic() {
        running = false
        micThread?.join(1500)
        micThread = null
    }

    fun setMuted(muted: Boolean) {
        if (muted) { stopMic(); setState("IDLE") } else { startMic(); setState("IDLE") }
    }

    private fun rms(buf: ShortArray, n: Int): Double {
        var s = 0.0
        for (i in 0 until n) s += buf[i].toDouble() * buf[i]
        return Math.sqrt(s / n)
    }

    /** Читает микрофон, режет поток на фразы по громкости (адаптивный порог), фразы отдаёт в GigaAM. */
    private fun micLoop() {
        val minBuf = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val rec = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, maxOf(minBuf, FRAME * 8))
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            UiBus.state("ERROR", "микрофон занят или нет доступа"); running = false; return
        }
        rec.startRecording()
        val frame = ShortArray(FRAME)
        val ring = ArrayDeque<ShortArray>()
        val seg = ArrayList<ShortArray>()
        var floor = 150.0
        var inSpeech = false
        var voiced = 0
        var silence = 0
        var voicedTotal = 0
        try {
            while (running) {
                val n = rec.read(frame, 0, FRAME)
                if (n <= 0) continue
                if (speaking) { ring.clear(); seg.clear(); inSpeech = false; voiced = 0; continue }   // не слушаем свою озвучку
                val level = rms(frame, n)
                val thr = maxOf(450.0, floor * 3.0)
                val isVoice = level > thr
                if (!isVoice) floor = floor * 0.97 + level * 0.03          // фон подстраивается
                val copy = frame.copyOf(n)
                if (!inSpeech) {
                    ring.addLast(copy); if (ring.size > PREROLL) ring.removeFirst()
                    voiced = if (isVoice) voiced + 1 else 0
                    if (voiced >= 2) {
                        inSpeech = true; silence = 0; voicedTotal = voiced
                        seg.clear(); seg.addAll(ring)
                        if (stateName == "IDLE") setState("WAKE")
                    }
                } else {
                    seg.add(copy)
                    if (isVoice) { silence = 0; voicedTotal++ } else silence++
                    if (silence >= END_SILENCE || seg.size >= MAX_FRAMES) {
                        val total = seg.sumOf { it.size }
                        val pcm = ShortArray(total)
                        var o = 0
                        for (s in seg) { System.arraycopy(s, 0, pcm, o, s.size); o += s.size }
                        inSpeech = false; voiced = 0; ring.clear(); seg.clear()
                        if (voicedTotal >= MIN_VOICED) enqueue(pcm) else if (stateName == "WAKE") setState("IDLE")
                    }
                }
            }
        } finally {
            rec.stop(); rec.release()
        }
    }

    private fun enqueue(pcm: ShortArray) {
        if (queued.get() >= 2) return                      // не копим очередь, если телефон не успевает
        queued.incrementAndGet()
        infer.execute {
            try {
                val t0 = System.currentTimeMillis()
                val g = gigaam
                var text: String
                if (g != null && pcm.size > GATE_SAMPLES && System.currentTimeMillis() >= armedUntil) {
                    // слово «Джарвис» в начале фразы: сначала расшифровываем только первые ~1,6 с.
                    // Болтовня вокруг отсеивается за ~1 с вместо расшифровки всей фразы (на этом телефоне это 2-9 с).
                    val head = g.recognize(pcm.copyOfRange(0, GATE_SAMPLES)).trim()
                    val w = Core.wake(head)
                    if (w == null || !w.woke) {
                        android.util.Log.i("Jarvis", "GigaAM %d мс (голова %.1f из %.1f с): без «Джарвис»: %s".format(
                            System.currentTimeMillis() - t0, GATE_SAMPLES / 16000.0, pcm.size / 16000.0, head))
                        if (stateName == "WAKE") setState("IDLE")
                        return@execute
                    }
                    text = g.recognize(pcm).trim()
                } else {
                    text = g?.recognize(pcm)?.trim().orEmpty()
                }
                android.util.Log.i("Jarvis", "GigaAM %d мс (%.1f с звука): %s".format(
                    System.currentTimeMillis() - t0, pcm.size / 16000.0, text))
                if (text.isNotEmpty()) onUtterance(text)
                else if (stateName == "WAKE") setState("IDLE")
            } catch (e: Throwable) {
                android.util.Log.e("Jarvis", "recognize", e)
                setState("ERROR", "распознавание: ${e.message}")
                main.postDelayed({ if (stateName == "ERROR") setState("IDLE") }, 4000)   // разовый сбой не должен залипать
            } finally {
                queued.decrementAndGet()
            }
        }
    }

    private fun setState(s: String, text: String = "") { stateName = s; UiBus.state(s, text) }

    private fun onUtterance(raw: String) {
        val text = raw.trim()
        val now = System.currentTimeMillis()
        val command: String
        if (now < armedUntil) {
            armedUntil = 0
            command = Core.wake(text)?.takeIf { it.woke }?.rest ?: text
        } else {
            val w = Core.wake(text)
            if (w == null || !w.woke) { setState("IDLE"); return }
            if (w.rest.isBlank()) {                       // только «Джарвис» — ждём команду
                armedUntil = now + ARM_MS
                setState("LISTENING")
                main.postDelayed({ if (System.currentTimeMillis() >= armedUntil && stateName == "LISTENING") setState("IDLE") }, ARM_MS + 200)
                return
            }
            command = w.rest
        }
        if (command.isBlank()) { setState("IDLE"); return }
        submit(command, "voice")
    }

    /** Команда из голоса или из строки ввода: телефон -> ядро -> озвучка. */
    fun submit(text: String, source: String) {
        Thread {
            setState("THINKING")
            val norm = Core.digits(text)
            val answer = control.handle(norm)
                ?: Core.command(text)
                ?: "Ядро Джарвиса не отвечает. Открой Termux, оно запустится само."
            val reply = answer.ifBlank { "Не понял команду" }
            UiBus.event(source, text, reply)
            speak(reply)
        }.start()
    }

    // ---------- голос ----------
    override fun onInit(status: Int) {
        if (status != TextToSpeech.SUCCESS) return
        val r = tts?.setLanguage(Locale("ru", "RU"))
        ttsReady = r != TextToSpeech.LANG_MISSING_DATA && r != TextToSpeech.LANG_NOT_SUPPORTED
        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) { setState("SPEAKING") }
            override fun onDone(id: String?) { endSpeaking() }
            @Deprecated("old api") override fun onError(id: String?) { endSpeaking() }
        })
    }

    private fun endSpeaking() {
        main.postDelayed({ speaking = false }, 400)       // хвост озвучки не должен попасть в микрофон
        setState("IDLE")
    }

    private fun speak(text: String) {
        if (Prefs.get(this, "silent") || !ttsReady) { setState("IDLE"); return }
        speaking = true
        @Suppress("DEPRECATION")
        tts?.speak(text, TextToSpeech.QUEUE_FLUSH, hashMapOf(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID to "k"))
    }

    override fun onDestroy() {
        instance = null
        running = false
        infer.shutdownNow()
        gigaam?.close()
        tts?.shutdown()
        wake?.release()
        super.onDestroy()
    }
}
