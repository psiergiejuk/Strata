package dev.strata.ui

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Paint
import android.graphics.Rect
import android.os.Bundle
import android.util.Log
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.OutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Thin zero-NDK, zero-JNI Kotlin host for a pure-STRATA android-arm64 UI binary.
 *
 * Protocol (SUI1):
 *   Host -> STRATA (stdin, 16 bytes LE):
 *     i32 type (1=INIT, 2=DOWN, 3=MOVE, 4=UP, 5=KEY, 6=TICK, 9=QUIT), i32 a, i32 b, i32 c
 *   STRATA -> Host (stdout):
 *     "SUI1" (4B) + u32 width LE + u32 height LE + u32 flags LE + RGBA8888 pixels (width*height*4B)
 */
class MainActivity : Activity(), SurfaceHolder.Callback {

    private lateinit var surfaceView: SurfaceView
    private var proc: Process? = null
    private var stdinStream: OutputStream? = null
    private val running = AtomicBoolean(false)
    private val events = LinkedBlockingQueue<ByteArray>(128)
    private var readerThread: Thread? = null
    private var writerThread: Thread? = null

    @Volatile private var fbWidth = 320
    @Volatile private var fbHeight = 240
    private val dstRect = Rect()
    private val paint = Paint().apply { isFilterBitmap = false }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        surfaceView = SurfaceView(this)
        surfaceView.holder.addCallback(this)
        surfaceView.setOnTouchListener { v, ev ->
            val lx = ((ev.x / v.width.coerceAtLeast(1)) * fbWidth).toInt().coerceIn(0, fbWidth - 1)
            val ly = ((ev.y / v.height.coerceAtLeast(1)) * fbHeight).toInt().coerceIn(0, fbHeight - 1)
            when (ev.actionMasked) {
                MotionEvent.ACTION_DOWN -> enqueueEvent(2, lx, ly, 0)
                MotionEvent.ACTION_MOVE -> enqueueEvent(3, lx, ly, 0)
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> enqueueEvent(4, lx, ly, 0)
            }
            true
        }
        setContentView(surfaceView)
    }

    override fun surfaceCreated(holder: SurfaceHolder) {
        startStrataProcess(holder)
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
        enqueueEvent(1, width, height, 0)
    }

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        stopStrataProcess()
    }

    override fun onDestroy() {
        stopStrataProcess()
        super.onDestroy()
    }

    private fun enqueueEvent(type: Int, a: Int, b: Int, c: Int) {
        val buf = ByteBuffer.allocate(16).order(ByteOrder.LITTLE_ENDIAN)
        buf.putInt(type).putInt(a).putInt(b).putInt(c)
        events.offer(buf.array())
    }

    private fun startStrataProcess(holder: SurfaceHolder) {
        if (running.getAndSet(true)) return
        val binPath = "${applicationInfo.nativeLibraryDir}/libstrata_app.so"
        try {
            val p = ProcessBuilder(binPath).redirectErrorStream(false).start()
            proc = p
            stdinStream = p.outputStream

            // Forward stderr to Logcat
            Thread {
                p.errorStream.bufferedReader().useLines { lines ->
                    lines.forEach { Log.w(TAG, it) }
                }
            }.start()

            // Dedicated event writer thread
            writerThread = Thread {
                val out = p.outputStream
                try {
                    while (running.get()) {
                        val ev = events.take()
                        out.write(ev)
                        out.flush()
                    }
                } catch (_: Exception) {
                    // Process exited
                }
            }.apply { start() }

            // Frame reader & SurfaceView blitter thread
            readerThread = Thread {
                val dis = DataInputStream(BufferedInputStream(p.inputStream, 65536))
                val hdr = ByteArray(16)
                var pixels = ByteArray(0)
                var bitmap: Bitmap? = null
                try {
                    while (running.get()) {
                        dis.readFully(hdr)
                        if (hdr[0] != 'S'.code.toByte() || hdr[1] != 'U'.code.toByte() ||
                            hdr[2] != 'I'.code.toByte() || hdr[3] != '1'.code.toByte()
                        ) {
                            Log.e(TAG, "Invalid SUI1 frame header")
                            break
                        }
                        val hb = ByteBuffer.wrap(hdr).order(ByteOrder.LITTLE_ENDIAN)
                        hb.position(4)
                        val w = hb.int
                        val h = hb.int
                        hb.int // flags (reserved)
                        if (w <= 0 || h <= 0 || w > 4096 || h > 4096) break
                        fbWidth = w
                        fbHeight = h
                        val need = w * h * 4
                        if (pixels.size != need) pixels = ByteArray(need)
                        dis.readFully(pixels)

                        val bmp = bitmap?.takeIf { it.width == w && it.height == h }
                            ?: Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { bitmap = it }
                        bmp.copyPixelsFromBuffer(ByteBuffer.wrap(pixels))

                        val canvas = holder.lockCanvas()
                        if (canvas != null) {
                            try {
                                dstRect.set(0, 0, canvas.width, canvas.height)
                                canvas.drawBitmap(bmp, null, dstRect, paint)
                            } finally {
                                holder.unlockCanvasAndPost(canvas)
                            }
                        }
                    }
                } catch (_: Exception) {
                    // EOF / surface closed
                }
            }.apply { start() }
        } catch (e: Exception) {
            Log.e(TAG, "Failed to exec $binPath", e)
            running.set(false)
        }
    }

    private fun stopStrataProcess() {
        if (!running.getAndSet(false)) return
        enqueueEvent(9, 0, 0, 0)
        try { stdinStream?.close() } catch (_: Exception) {}
        proc?.destroy()
        proc = null
        readerThread?.interrupt()
        writerThread?.interrupt()
        readerThread = null
        writerThread = null
    }

    companion object {
        private const val TAG = "StrataUI"
    }
}
