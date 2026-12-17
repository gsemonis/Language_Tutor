import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Feedback, type LessonInfo, type Step } from './api'
import { openMic, play, playAll, Recorder, stopPlayback } from './audio'
import './index.css'

const SAVED_SESSION = 'langtutor.session'

export default function App() {
  const [step, setStep] = useState<Step | null>(null)
  const [error, setError] = useState('')

  const begin = async (load: () => Promise<{ step: Step }>) => {
    setError('')
    try {
      await openMic() // needs a click first; also lets the page play audio
      const { step } = await load()
      localStorage.setItem(SAVED_SESSION, String(step.session_id))
      setStep(step)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }

  if (step)
    return (
      <Lesson
        first={step}
        onExit={() => {
          stopPlayback()
          setStep(null)
        }}
      />
    )
  return <Home error={error} onStart={(id) => begin(() => api.start(id))} onResume={(sid) => begin(() => api.current(sid))} />
}

// --- lesson list -----------------------------------------------------------------------

function Home(props: { error: string; onStart: (id: number) => void; onResume: (sid: number) => void }) {
  const [lessons, setLessons] = useState<LessonInfo[]>([])
  const [resume, setResume] = useState<Step | null>(null)
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    api.lessons().then(setLessons, (e) => setLoadError(`Can't reach the tutor server: ${e.message}`))
    const sid = Number(localStorage.getItem(SAVED_SESSION))
    if (sid)
      api.current(sid).then(
        ({ step }) => setResume(step.kind === 'done' ? null : step),
        () => localStorage.removeItem(SAVED_SESSION),
      )
  }, [])

  const next = lessons.find((l) => l.status !== 'done')
  return (
    <main className="home">
      <h1>Language Tutor</h1>
      <p className="muted">Venezuelan Spanish, one lesson a day.</p>
      {(props.error || loadError) && <p className="error">{props.error || loadError}</p>}
      {resume && (
        <button className="primary big" onClick={() => props.onResume(resume.session_id)}>
          Continue where you left off ({resume.phase_title}, {resume.position} of {resume.total})
        </button>
      )}
      <ol className="lessons">
        {lessons.map((l) => (
          <li key={l.id} className={l === next ? 'next' : l.status}>
            <div>
              <strong>
                {l.id}. {l.title}
              </strong>
              <span className="muted"> · {l.items} new</span>
              {l.status === 'done' && <span className="badge">done</span>}
              {l === next && <div className="goals">{l.goals.join(' · ')}</div>}
            </div>
            <button className={l === next ? 'primary' : ''} onClick={() => props.onStart(l.id)}>
              {l.status === 'done' ? 'Again' : 'Start'}
            </button>
          </li>
        ))}
      </ol>
    </main>
  )
}

// --- one lesson ------------------------------------------------------------------------

function Lesson({ first, onExit }: { first: Step; onExit: () => void }) {
  const [step, setStep] = useState(first)
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [pending, setPending] = useState<Step | null>(null) // next step, shown after Continue
  const [readyFor, setReadyFor] = useState(0) // id of the step whose prompt audio has finished
  const [recording, setRecording] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const recorder = useRef(new Recorder())
  const promptEnd = useRef(0)
  const playToken = useRef(0)

  // Play the prompt whenever a new step appears.
  useEffect(() => {
    let stopped = false
    const token = ++playToken.current
    const cancelled = () => stopped || playToken.current !== token
    promptEnd.current = performance.now()
    const run = async () => {
      if (step.kind === 'listen') await playAll(step.audio, cancelled)
      else if (step.kind === 'say' && step.audio[0]) await play(step.audio[0])
      if (!cancelled()) {
        setReadyFor(step.id)
        promptEnd.current = performance.now()
      }
    }
    run()
    return () => {
      stopped = true
      stopPlayback()
    }
  }, [step])
  const ready = readyFor === step.id

  const replay = useCallback(() => {
    const token = ++playToken.current
    if (step.kind === 'listen') playAll(step.audio, () => playToken.current !== token)
    else if (step.audio[0]) play(step.audio[0])
  }, [step])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    setError('')
    try {
      await fn()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const advance = () => run(async () => setStep((await api.next(step)).step))

  const giveUp = () =>
    run(async () => {
      const { step: next } = await api.skip(step)
      setFeedback({
        verdict: 'wrong', heard: '', expected: step.es, note: '', differing: [], retry: false,
        revealed: true, rating: 'again', pron: null,
      })
      setPending(next)
      if (step.audio[0]) play(step.audio[0])
    })

  const proceed = () => {
    if (!pending) return
    setFeedback(null)
    setStep(pending)
    setPending(null)
  }

  // --- recording -------------------------------------------------------------------
  const answering = (step.kind === 'say' || step.kind === 'recall') && !pending && !busy
  const pressStart = useRef(0)

  const startRecording = () => {
    if (!answering || recorder.current.recording) return
    stopPlayback()
    playToken.current++
    pressStart.current = performance.now()
    recorder.current.start()
    setRecording(true)
  }

  const stopRecording = async () => {
    if (!recorder.current.recording) return
    setRecording(false)
    const blob = await recorder.current.stop()
    if (!blob) {
      setError('Hold the button down while you speak.')
      return
    }
    const latency = Math.max(0, pressStart.current - promptEnd.current)
    await run(async () => {
      const r = await api.answer(step, blob, latency)
      setFeedback(r.feedback)
      if (r.feedback.retry) {
        promptEnd.current = performance.now()
        return
      }
      setPending(r.step)
      // Hear the model again after a recall answer or when the answer was shown.
      if ((step.kind === 'recall' || r.feedback.revealed) && step.audio[0]) play(step.audio[0])
    })
  }

  // Keyboard: hold Space to speak, Enter to go on, R to replay.
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.repeat) return
      if (e.code === 'Space') {
        e.preventDefault()
        startRecording()
      } else if (e.code === 'Enter') {
        if (pending) proceed()
        else if (step.kind === 'listen' && !busy) advance()
      } else if (e.code === 'KeyR') replay()
    }
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space') {
        e.preventDefault()
        stopRecording()
      }
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  })

  if (step.kind === 'done' && step.summary) {
    const s = step.summary
    return (
      <main className="lesson">
        <h1>¡Muy bien!</h1>
        <p>
          Lesson {s.lesson_id}, <em>{s.title}</em>, is done.
        </p>
        <ul className="summary">
          <li>{s.new_items} new phrases</li>
          <li>
            Repeated correctly: {s.said_correctly} of {s.said_total}
          </li>
          <li>
            Remembered on the first try: {s.first_try} of {s.recalled}
          </li>
          {s.practise_more.length > 0 && <li>Coming back soon: {s.practise_more.join(', ')}</li>}
        </ul>
        <button className="primary big" onClick={onExit}>
          Back to lessons
        </button>
      </main>
    )
  }

  const hideSpanish = step.kind === 'recall' && !feedback?.revealed && !pending
  return (
    <main className="lesson">
      <header>
        <button className="link" onClick={onExit}>
          ← Lessons
        </button>
        <span className="phase">
          {step.phase_title} · {step.position} of {step.total}
        </span>
      </header>

      <section className="card">
        {step.kind === 'recall' && <p className="instruction">Say it in Spanish:</p>}
        {step.kind === 'recall' ? <h2 className="en big">{step.en}</h2> : <h2 className="es big">{step.es}</h2>}
        {step.kind !== 'recall' && <p className="en">{step.en}</p>}
        {!hideSpanish && step.kind === 'recall' && <p className="es">{step.es}</p>}
        {step.notes && step.kind !== 'recall' && <p className="notes">{step.notes}</p>}
        {step.kind === 'say' && <p className="instruction">Listen, then say it.</p>}
      </section>

      {feedback && <FeedbackPanel fb={feedback} />}
      {error && <p className="error">{error}</p>}

      <div className="controls">
        {step.kind === 'listen' && (
          <>
            <button onClick={replay}>Play again</button>
            <button className="primary" disabled={busy || !ready} onClick={advance}>
              Next
            </button>
          </>
        )}

        {pending && (
          <button className="primary big" onClick={proceed}>
            Continue
          </button>
        )}

        {(step.kind === 'say' || step.kind === 'recall') && !pending && (
          <>
            <button
              className={`talk ${recording ? 'on' : ''}`}
              disabled={busy}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId)
                startRecording()
              }}
              onPointerUp={stopRecording}
              onPointerCancel={stopRecording}
              onContextMenu={(e) => e.preventDefault()}
            >
              {busy ? 'Checking…' : recording ? 'Listening… release when done' : 'Hold to speak'}
            </button>
            <div className="row">
              {step.kind === 'say' && <button onClick={replay}>Hear it again</button>}
              {step.kind === 'recall' && (
                <button disabled={busy} onClick={giveUp}>
                  Show me
                </button>
              )}
            </div>
          </>
        )}
      </div>
      <p className="keys muted">Keys: hold Space to speak · Enter to continue · R to replay</p>
    </main>
  )
}

// --- feedback --------------------------------------------------------------------------

const VERDICT_TEXT: Record<Feedback['verdict'], string> = {
  correct: '¡Eso! Correct.',
  near_miss: 'Almost.',
  wrong: 'Not quite.',
  unclear: "I didn't catch that.",
}

function FeedbackPanel({ fb }: { fb: Feedback }) {
  const ok = fb.verdict === 'correct'
  return (
    <section className={`feedback ${fb.verdict}`}>
      <strong>{fb.revealed && !ok ? 'Here it is:' : VERDICT_TEXT[fb.verdict]}</strong>
      {fb.revealed && !ok && <p className="es big">{fb.expected}</p>}
      {fb.heard && (
        <p>
          I heard: <span className="es">“{fb.heard}”</span>
        </p>
      )}
      {fb.note && <p>{fb.note}</p>}
      {fb.revealed && !ok && <p className="muted">Listen, and it will come back later.</p>}
      {fb.pron && (
        <div className="pron">
          <div className="words">
            {fb.pron.words.map((w, i) => (
              <span key={i} className={`word ${w.accuracy >= 80 ? 'good' : w.accuracy >= 60 ? 'ok' : 'low'}`} title={`${Math.round(w.accuracy)}`}>
                {w.word}
              </span>
            ))}
          </div>
          <p className="muted">
            Pronunciation {Math.round(fb.pron.overall)}
            {fb.pron.native !== null && ` (Paola scores ${Math.round(fb.pron.native)} on the same words)`}
          </p>
        </div>
      )}
    </section>
  )
}
