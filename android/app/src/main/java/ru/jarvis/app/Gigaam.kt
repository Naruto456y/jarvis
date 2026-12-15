package ru.jarvis.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import java.io.File
import java.nio.FloatBuffer
import java.nio.LongBuffer

/**
 * Распознавание GigaAM v3 (e2e CTC, int8) на телефоне: те же ONNX-файлы, что у Джарвиса на ПК.
 *   waveform -> preprocessor.onnx (gigaam_v3 из onnx-asr) -> model.onnx -> CTC greedy -> текст.
 * Модель (225 МБ) лежит не в APK, а в /sdcard/Android/data/ru.jarvis.app/files/gigaam/{model.onnx,vocab.txt}.
 */
class Gigaam(ctx: Context) {
    private val env = OrtEnvironment.getEnvironment()
    private val pre: OrtSession
    private val model: OrtSession
    private val vocab: List<String>
    private val blank: Int

    init {
        val dir = File(ctx.getExternalFilesDir(null), "gigaam")
        val modelFile = File(dir, "model.onnx")
        val vocabFile = File(dir, "vocab.txt")
        if (!modelFile.exists() || !vocabFile.exists())
            throw IllegalStateException("нет файлов GigaAM в ${dir.absolutePath}")
        val opts = OrtSession.SessionOptions().apply {
            setIntraOpNumThreads(3)   // 8 ядер A53: остальные остаются интерфейсу
            setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
        }
        val preFile = File(dir, "preprocessor.onnx")      // можно подменить без переустановки APK
        val preBytes = if (preFile.exists()) preFile.readBytes() else ctx.assets.open("gigaam/preprocessor.onnx").readBytes()
        pre = env.createSession(preBytes, OrtSession.SessionOptions())
        model = env.createSession(modelFile.absolutePath, opts)
        // строки вида «токен id»; «▁» — пробел; последний id — <blk>
        val map = HashMap<Int, String>()
        vocabFile.forEachLine { line ->
            val i = line.lastIndexOf(' ')
            if (i > 0) map[line.substring(i + 1).trim().toInt()] = line.substring(0, i)
        }
        blank = map.entries.firstOrNull { it.value == "<blk>" }?.key ?: (map.size - 1)
        vocab = (0..map.keys.max()).map { map[it] ?: "" }
    }

    /** pcm16 mono 16 кГц -> текст (с пунктуацией и цифрами, как у e2e-модели). */
    @Synchronized
    fun recognize(pcm: ShortArray): String {
        if (pcm.size < 16000 / 5) return ""
        val wave = FloatArray(pcm.size) { pcm[it] / 32768f }
        OnnxTensor.createTensor(env, FloatBuffer.wrap(wave), longArrayOf(1, wave.size.toLong())).use { w ->
            OnnxTensor.createTensor(env, LongBuffer.wrap(longArrayOf(wave.size.toLong())), longArrayOf(1)).use { wl ->
                pre.run(mapOf("waveforms" to w, "waveforms_lens" to wl)).use { f ->
                    // по индексу, не по имени: get(String) возвращает java.util.Optional, которого нет в Android 6
                    val feats = f.get(0) as OnnxTensor        // features
                    val lens = f.get(1) as OnnxTensor         // features_lens
                    model.run(mapOf("features" to feats, "feature_lengths" to lens)).use { out ->
                        @Suppress("UNCHECKED_CAST")
                        val lp = (out.get(0) as OnnxTensor).value as Array<Array<FloatArray>>
                        val frames = ((lens.value as LongArray)[0] - 1) / 4 + 1
                        return decode(lp[0], frames.toInt())
                    }
                }
            }
        }
    }

    private fun decode(lp: Array<FloatArray>, frames: Int): String {
        val sb = StringBuilder()
        var prev = -1
        for (t in 0 until minOf(frames, lp.size)) {
            val row = lp[t]
            var best = 0
            for (i in 1 until row.size) if (row[i] > row[best]) best = i
            if (best != prev && best != blank && best != 0) sb.append(vocab[best].replace('▁', ' '))
            prev = best
        }
        return sb.toString().trim()
    }

    fun close() { model.close(); pre.close() }
}
