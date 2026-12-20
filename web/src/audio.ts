// Playback of lesson clips and press-and-hold recording from the mic.

const player = new Audio()
player.setAttribute('playsinline', '')

// iPhone/iPad Safari only lets a page play audio that was started from a tap. Playing
// a moment of silence on the shared player during the Start tap unlocks it for the
// whole lesson. Call this synchronously inside the click handler.
const SILENCE =
  'data:audio/wav;base64,UklGRmQGAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YUAGAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA' // 0.1 s
export function unlockAudio() {
  player.src = SILENCE
  player.play().catch(() => {})
}

/** Play one clip; resolves when it ends (or fails). */
export function play(url: string): Promise<void> {
  return new Promise((resolve) => {
    player.pause()
    player.src = url
    player.onended = () => resolve()
    player.onerror = () => resolve()
    player.play().catch(() => resolve())
  })
}

export function stopPlayback() {
  player.pause()
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** Play clips one after another with a short gap. `cancelled` stops the sequence. */
export async function playAll(urls: string[], cancelled: () => boolean, gapMs = 700) {
  for (let i = 0; i < urls.length; i++) {
    if (cancelled()) return
    if (i > 0) await sleep(gapMs)
    if (cancelled()) return
    await play(urls[i])
  }
}

// The mic stream stays open for the whole lesson, so the sound card never has to wake
// up at the start of an answer (that clipped the first syllable in earlier tests).
let stream: MediaStream | null = null

export async function openMic(): Promise<void> {
  if (stream) return
  // Raw audio for pronunciation scoring: no echo cancellation or noise suppression
  // (they reshape speech, and nothing plays while the learner records). Auto gain
  // stays on so quiet mics are still heard.
  stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: true },
  })
}

export function closeMic() {
  stream?.getTracks().forEach((t) => t.stop())
  stream = null
}

const TAIL_MS = 250 // keep recording briefly after release so the last sound isn't cut
const MIN_MS = 300 // shorter than this is an accidental tap

export class Recorder {
  private rec: MediaRecorder | null = null
  private chunks: Blob[] = []
  private startedAt = 0

  start() {
    if (!stream) throw new Error('Microphone is not open')
    this.chunks = []
    this.rec = new MediaRecorder(stream)
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data)
    this.rec.start()
    this.startedAt = performance.now()
  }

  /** Stop and return the recording, or null if it was too short. */
  async stop(): Promise<Blob | null> {
    const rec = this.rec
    if (!rec) return null
    this.rec = null
    await sleep(TAIL_MS)
    const done = new Promise<void>((r) => (rec.onstop = () => r()))
    rec.stop()
    await done
    if (performance.now() - this.startedAt < MIN_MS + TAIL_MS) return null
    return new Blob(this.chunks, { type: rec.mimeType })
  }

  get recording() {
    return this.rec !== null
  }
}
