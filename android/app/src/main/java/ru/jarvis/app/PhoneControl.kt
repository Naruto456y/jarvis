package ru.jarvis.app

import android.app.SearchManager
import android.bluetooth.BluetoothAdapter
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.net.Uri
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.provider.AlarmClock
import android.provider.Settings
import android.view.KeyEvent
import java.util.Locale

/**
 * Управление самим телефоном: приложения, громкость, фонарик, Wi-Fi, яркость, будильник...
 * Вызывается раньше ядра Джарвиса: ядро знает команды ПК, а это команды Android.
 * handle() -> ответ или null («не моя команда», тогда фраза уходит в ядро).
 */
class PhoneControl(private val ctx: Context) {

    private val audio = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private var torchOn = false

    fun handle(raw: String): String? {
        val t = raw.lowercase(Locale("ru")).replace("ё", "е").replace(Regex("[^\\p{L}\\p{N}:\\s%]"), " ")
            .replace(Regex("\\s+"), " ").trim()
        if (t.isEmpty()) return null
        return try {
            torch(t) ?: volume(t) ?: brightness(t) ?: wifi(t) ?: bluetooth(t) ?: battery(t)
                ?: alarm(t) ?: timer(t) ?: media(t) ?: home(t) ?: dial(t) ?: openApp(t)
        } catch (e: SecurityException) {
            "Нет разрешения: ${e.message}"
        } catch (e: Exception) {
            "Не получилось: ${e.message}"
        }
    }

    private fun has(t: String, vararg words: String) = words.any { t.contains(it) }
    private fun on(t: String) = has(t, "включи", "зажги", "вруби", "запусти", "активируй")
    private fun off(t: String) = has(t, "выключи", "погаси", "отключи", "вырубь", "убери")

    private fun start(i: Intent) {
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(i)
    }

    // ---------- фонарик ----------
    private fun torch(t: String): String? {
        if (!has(t, "фонарик", "фонарь", "вспышку")) return null
        val cm = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val id = cm.cameraIdList.firstOrNull() ?: return "На телефоне нет вспышки"
        val want = when {
            off(t) -> false
            on(t) -> true
            else -> !torchOn
        }
        cm.setTorchMode(id, want)
        torchOn = want
        return if (want) "Фонарик включён" else "Фонарик выключен"
    }

    // ---------- громкость ----------
    private fun volume(t: String): String? {
        val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        val pct = Regex("(\\d{1,3})\\s*(%|процент)").find(t)?.groupValues?.get(1)?.toIntOrNull()
        return when {
            has(t, "громкость") && pct != null -> {
                audio.setStreamVolume(AudioManager.STREAM_MUSIC, (max * pct.coerceIn(0, 100) / 100f).toInt(), 0)
                "Громкость $pct процентов"
            }
            has(t, "без звука", "выключи звук", "заглуши", "mute") -> {
                audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0); "Звук выключен"
            }
            has(t, "громче", "погромче", "прибавь звук", "прибавь громкость", "увеличь громкость") -> {
                repeat(2) { audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, 0) }
                "Громкость ${level(max)} процентов"
            }
            has(t, "тише", "потише", "убавь звук", "убавь громкость", "уменьши громкость") -> {
                repeat(2) { audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, 0) }
                "Громкость ${level(max)} процентов"
            }
            else -> null
        }
    }

    private fun level(max: Int) = audio.getStreamVolume(AudioManager.STREAM_MUSIC) * 100 / max

    // ---------- яркость (нужно разрешение «Изменение системных настроек») ----------
    private fun brightness(t: String): String? {
        if (!has(t, "яркость", "ярче", "темнее", "затемни")) return null
        if (!Settings.System.canWrite(ctx)) {
            start(Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + ctx.packageName)))
            return "Разреши мне менять настройки, и повтори"
        }
        val cr = ctx.contentResolver
        val cur = Settings.System.getInt(cr, Settings.System.SCREEN_BRIGHTNESS, 128)
        val pct = Regex("(\\d{1,3})\\s*(%|процент)").find(t)?.groupValues?.get(1)?.toIntOrNull()
        val next = when {
            pct != null -> (255 * pct.coerceIn(1, 100) / 100f).toInt()
            has(t, "ярче", "увеличь", "прибавь", "повысь") -> (cur + 60).coerceAtMost(255)
            else -> (cur - 60).coerceAtLeast(10)
        }
        Settings.System.putInt(cr, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
        Settings.System.putInt(cr, Settings.System.SCREEN_BRIGHTNESS, next)
        return "Яркость ${next * 100 / 255} процентов"
    }

    // ---------- Wi-Fi и Bluetooth ----------
    @Suppress("DEPRECATION")
    private fun wifi(t: String): String? {
        if (!has(t, "вайфай", "вай фай", "wi fi", "wifi", "вай-фай")) return null
        val wm = ctx.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
        return when {
            off(t) -> { wm.isWifiEnabled = false; "Wi-Fi выключен" }
            on(t) -> { wm.isWifiEnabled = true; "Wi-Fi включён" }
            else -> if (wm.isWifiEnabled) "Wi-Fi включён" else "Wi-Fi выключен"
        }
    }

    @Suppress("DEPRECATION")
    private fun bluetooth(t: String): String? {
        if (!has(t, "блютуз", "bluetooth", "блютус")) return null
        val bt = BluetoothAdapter.getDefaultAdapter() ?: return "На телефоне нет Bluetooth"
        return when {
            off(t) -> { bt.disable(); "Bluetooth выключен" }
            on(t) -> { bt.enable(); "Bluetooth включён" }
            else -> if (bt.isEnabled) "Bluetooth включён" else "Bluetooth выключен"
        }
    }

    // ---------- батарея ----------
    private fun battery(t: String): String? {
        if (!has(t, "заряд", "батаре", "аккумулятор")) return null
        val bm = ctx.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val pct = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        return "Заряд $pct процентов"
    }

    // ---------- будильник и таймер (числа уже в цифрах: «семь тридцать» -> «7 30») ----------
    private fun alarm(t: String): String? {
        if (!has(t, "будильник", "разбуди")) return null
        if (off(t) || has(t, "отмени", "удали")) {
            start(Intent(AlarmClock.ACTION_SHOW_ALARMS)); return "Открываю будильники"
        }
        val m = Regex("(\\d{1,2})[: ](\\d{2})").find(t) ?: Regex("(\\d{1,2})").find(t)
        val h = m?.groupValues?.get(1)?.toIntOrNull() ?: return "На сколько поставить будильник?"
        val min = if (m.groupValues.size > 2) m.groupValues[2].toIntOrNull() ?: 0 else 0
        var hour = h
        if (has(t, "вечера", "дня") && hour < 12) hour += 12
        start(Intent(AlarmClock.ACTION_SET_ALARM)
            .putExtra(AlarmClock.EXTRA_HOUR, hour % 24)
            .putExtra(AlarmClock.EXTRA_MINUTES, min)
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
        return "Будильник на %d:%02d".format(hour % 24, min)
    }

    private fun timer(t: String): String? {
        if (!has(t, "таймер")) return null
        val n = Regex("(\\d+)").find(t)?.groupValues?.get(1)?.toIntOrNull() ?: return "На сколько поставить таймер?"
        val sec = when {
            has(t, "час") -> n * 3600
            has(t, "секунд") -> n
            else -> n * 60
        }
        start(Intent(AlarmClock.ACTION_SET_TIMER)
            .putExtra(AlarmClock.EXTRA_LENGTH, sec)
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true))
        return "Таймер на $n " + when {
            has(t, "час") -> "ч"
            has(t, "секунд") -> "сек"
            else -> "мин"
        }
    }

    // ---------- музыка: медиаклавиши ----------
    private fun mediaKey(code: Int) {
        audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
        audio.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
    }

    private fun media(t: String): String? {
        return when {
            has(t, "следующий трек", "следующую песню", "дальше трек", "следующий") && has(t, "трек", "песн", "следующий") && !has(t, "открой") -> {
                mediaKey(KeyEvent.KEYCODE_MEDIA_NEXT); "Следующий трек"
            }
            has(t, "предыдущий трек", "предыдущую песню", "прошлый трек") -> {
                mediaKey(KeyEvent.KEYCODE_MEDIA_PREVIOUS); "Предыдущий трек"
            }
            t == "пауза" || has(t, "поставь на паузу", "останови музыку", "стоп музыка") -> {
                mediaKey(KeyEvent.KEYCODE_MEDIA_PAUSE); "Пауза"
            }
            t == "продолжи" || has(t, "продолжи музыку", "играй дальше", "сними с паузы") -> {
                mediaKey(KeyEvent.KEYCODE_MEDIA_PLAY); "Играю"
            }
            else -> null
        }
    }

    // ---------- домой / звонок ----------
    private fun home(t: String): String? {
        if (t == "домой" || has(t, "на главный экран", "на рабочий стол", "сверни все")) {
            start(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)); return "Домой"
        }
        return null
    }

    private fun dial(t: String): String? {
        if (!has(t, "позвони", "набери", "вызови номер")) return null
        val num = Regex("(\\+?\\d[\\d ]{5,})").find(t)?.value?.replace(" ", "")
            ?: return "Скажи номер цифрами, имена контактов пока не умею"
        start(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$num")))
        return "Набираю $num"
    }

    // ---------- приложения ----------
    private val aliases = mapOf(
        "ютуб" to listOf("youtube", "ютуб"), "ютьюб" to listOf("youtube"),
        "камера" to listOf("camera", "камера"), "камеру" to listOf("camera", "камера"),
        "настройки" to listOf("settings", "настройки"), "калькулятор" to listOf("calculator", "калькулятор"),
        "галерея" to listOf("gallery", "галерея", "photos"), "галерею" to listOf("gallery", "галерея"),
        "часы" to listOf("clock", "часы"), "браузер" to listOf("browser", "chrome", "браузер"),
        "хром" to listOf("chrome"), "телеграм" to listOf("telegram"), "телеграмм" to listOf("telegram"),
        "вацап" to listOf("whatsapp"), "ватсап" to listOf("whatsapp"), "контакты" to listOf("contacts", "контакты"),
        "сообщения" to listOf("messag", "сообщения", "sms"), "телефон" to listOf("dialer", "телефон"),
        "термукс" to listOf("termux"), "карты" to listOf("maps", "карты"), "музыка" to listOf("music", "музыка"),
        "почта" to listOf("mail", "почта"), "файлы" to listOf("files", "explorer", "файлы", "проводник"),
        "проводник" to listOf("explorer", "проводник", "files"), "диктофон" to listOf("recorder", "диктофон"),
        "заметки" to listOf("notes", "заметки"), "погода" to listOf("weather", "погода"),
        "плей маркет" to listOf("vending"), "магазин" to listOf("vending"),
    )

    private fun openApp(t: String): String? {
        val m = Regex("^(?:джарвис |кеша |кеш )?(?:открой|запусти|включи|открыть|запустить)\\s+(?:приложение\\s+)?(.+)$").find(t)
            ?: return null
        val q = m.groupValues[1].trim()
        if (q.isEmpty()) return null
        val pm = ctx.packageManager
        val launch = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = pm.queryIntentActivities(launch, 0)
        val keys = aliases[q] ?: aliases.entries.firstOrNull { q.contains(it.key) }?.value ?: listOf(q)
        var best: Pair<Int, android.content.pm.ResolveInfo>? = null
        for (ri in apps) {
            val label = ri.loadLabel(pm).toString().lowercase(Locale("ru")).replace("ё", "е")
            val pkg = ri.activityInfo.packageName.lowercase()
            for (k in keys) {
                val score = when {
                    label == k -> 100
                    label.startsWith(k) -> 80
                    label.contains(k) -> 60
                    pkg.contains(k) -> 40
                    else -> 0
                }
                if (score > (best?.first ?: 0)) best = score to ri
            }
        }
        val ri = best?.second ?: return null   // не нашли — пусть ответит ядро («открой» может быть командой ПК)
        val i = pm.getLaunchIntentForPackage(ri.activityInfo.packageName) ?: return null
        start(i)
        return "Открываю " + ri.loadLabel(pm)
    }
}
