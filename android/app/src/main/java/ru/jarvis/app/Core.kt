package ru.jarvis.app

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Связь с ядром Джарвиса, которое работает в Termux (phone/server.py, localhost:8765). */
object Core {
    private const val BASE = "http://127.0.0.1:8765"

    private fun request(path: String, body: JSONObject?, readTimeoutMs: Int = 60000): String? {
        return try {
            val conn = URL(BASE + path).openConnection() as HttpURLConnection
            conn.connectTimeout = 2000
            conn.readTimeout = readTimeoutMs
            if (body != null) {
                conn.requestMethod = "POST"
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } catch (e: Exception) {
            null
        }
    }

    /** Ответ ядра на команду или null, если ядро не запущено. */
    fun command(text: String): String? {
        val resp = request("/api/command", JSONObject().put("text", text)) ?: return null
        return try { JSONObject(resp).optString("result", "") } catch (e: Exception) { null }
    }

    class Wake(val woke: Boolean, val rest: String)

    /** Есть ли в фразе слово «Джарвис» и что после него. null — ядро недоступно. */
    fun wake(text: String): Wake? {
        val resp = request("/api/wake", JSONObject().put("text", text), 5000) ?: return null
        return try {
            val j = JSONObject(resp)
            Wake(j.optBoolean("woke", false), j.optString("rest", text))
        } catch (e: Exception) { null }
    }

    /** «семь тридцать» -> «7:30»: числа словами в цифры (тем же разбором, что и на ПК). */
    fun digits(text: String): String {
        val resp = request("/api/digits", JSONObject().put("text", text), 3000) ?: return text
        return try { JSONObject(resp).optString("text", text) } catch (e: Exception) { text }
    }

    /** Список команд для панели «Команды» (JSON как у десктопного моста). */
    fun commandsJson(): String = request("/api/commands", null, 10000) ?: "[]"

    fun alive(): Boolean = request("/health", null, 2000) != null
}
