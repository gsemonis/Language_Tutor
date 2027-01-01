import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  type ChatLine,
  isLine,
  isRecall, isTyped,
  type CanDoRating,
  type Feedback,
  type Gender,
  type LessonInfo,
  type LessonNote,
  type FormRow,
  type PatternInfo,
  type PronScore,
  type Step,
  type TutorAnswer,
  type UnitInfo,
  type WordPiece,
  type WordScore,
} from './api'
import { openMic, play, playAll, Recorder, stopPlayback, unlockAudio } from './audio'
import './index.css'

export default function App() {
  const [step, setStep] = useState<Step | null>(null)
  const [error, setError] = useState('')

  const begin = async (load: () => Promise<{ step: Step }>) => {
    unlockAudio() // must happen inside the tap, before any await (iPhone Safari)
    setError('')
    try {
      await openMic() // needs a click first; also lets the page play audio
      const { step } = await load()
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
  return (
    <Home
      error={error}
      onStart={(id, fresh) => begin(() => api.start(id, fresh))}
      onResume={(sid) => begin(() => api.current(sid))}
      onPractice={() => begin(() => api.practiceRound())}
    />
  )
}

// --- lesson list -----------------------------------------------------------------------

function Home(props: {
  error: string
  onStart: (id: number, fresh?: boolean) => void
  onResume: (sid: number) => void
  onPractice: () => void
}) {
  const [lessons, setLessons] = useState<LessonInfo[]>([])
  const [units, setUnits] = useState<UnitInfo[]>([])
  const [patterns, setPatterns] = useState<PatternInfo[]>([])
  const [asking, setAsking] = useState(false)
  const [resume, setResume] = useState<(Step & { lesson_id: number; lesson_title: string; practice?: boolean }) | null>(null)
  const [loadError, setLoadError] = useState('')
  const [name, setName] = useState<string | null>(null) // null until loaded
  const [nameDraft, setNameDraft] = useState('')
  const [gender, setGender] = useState<Gender | '' | null>(null) // null until loaded, '' not set yet
  const saveGender = (g: Gender) => api.setGender(g).then((r) => setGender(r.gender), (err) => setLoadError(err.message))

  useEffect(() => {
    api.lessons().then(setLessons, (e) => setLoadError(`Can't reach the tutor server: ${e.message}`))
    api.units().then(setUnits, () => setUnits([]))
    api.patterns().then(setPatterns, () => setPatterns([]))
    api.settings().then(
      (s) => {
        setName(s.name)
        setGender(s.gender)
      },
      () => setName(null),
    )
    api.open().then(({ step }) => setResume(step), () => setResume(null))
  }, [])

  const next = lessons.find((l) => l.status !== 'done' && !l.extra)
  const groups = unitGroups(lessons, units)
  return (
    <main className="home">
      <header>
        <span />
        <span />
        <button className="link ask-link" onClick={() => setAsking((v) => !v)}>
          Ask
        </button>
      </header>
      {asking && <AskPanel step={null} feedback={null} onClose={() => setAsking(false)} />}
      <h1>Language Tutor</h1>
      <p className="muted">Venezuelan Spanish, one lesson a day.</p>
      {(props.error || loadError) && <p className="error">{props.error || loadError}</p>}
      {name === '' && (
        <form
          className="card name-form"
          onSubmit={(e) => {
            e.preventDefault()
            api.setName(nameDraft).then((r) => setName(r.name), (err) => setLoadError(err.message))
          }}
        >
          <label htmlFor="name">Your first name, for the conversations (“Me llamo …”):</label>
          <div className="row">
            <input id="name" value={nameDraft} onChange={(e) => setNameDraft(e.target.value)} autoComplete="given-name" />
            <button className="primary" disabled={!nameDraft.trim()}>
              Save
            </button>
          </div>
        </form>
      )}
      {gender === '' && (
        <section className="card name-form">
          <p>In the conversations, should the tutor talk to you as a man or a woman? (encantado / encantada)</p>
          <div className="row">
            <button onClick={() => saveGender('male')}>A man</button>
            <button onClick={() => saveGender('female')}>A woman</button>
            <button onClick={() => saveGender('unspecified')}>Rather not say</button>
          </div>
        </section>
      )}
      {resume && (
        <button className="primary big" onClick={() => props.onResume(resume.session_id)}>
          {resume.practice ? 'Continue practice' : `Continue lesson ${resume.lesson_id}, ${resume.lesson_title}`}
          {resume.kind !== 'intro' && `: ${resume.phase_title}, ${resume.position} of ${resume.total}`}
        </button>
      )}
      {lessons.some((l) => l.status === 'done') && !resume?.practice && (
        <button className="practice-more" onClick={props.onPractice}>
          Practice more <span className="muted">· about 10 minutes</span>
        </button>
      )}
      {groups.map((u) => {
        const done = u.lessons.filter((l) => l.status === 'done').length
        return (
          <details
            key={u.id}
            className="unit"
            open={u.id === 0 ? u.lessons.some((l) => l.status !== 'done') : next ? u.lessons.includes(next) : u === groups.at(-1)}
          >
            <summary>
              <strong>
                {u.id === 0 ? 'Any time' : `Unit ${u.id}`}
                {u.title && ` · ${u.title}`}
              </strong>
              <span className="muted">
                {' '}
                · {done} of {u.lessons.length} done
              </span>
            </summary>
            <LessonList lessons={u.lessons} next={next} onStart={props.onStart} />
          </details>
        )
      })}
      {patterns.length > 0 && (
        <details className="unit">
          <summary>
            <strong>Who? tables</strong>
            <span className="muted"> · verb forms by person</span>
          </summary>
          {patterns.map((p) => (
            <section key={p.id} className="card pattern">
              <FormTable title={p.title} rows={p.rows} notes={p.notes} onPlay={(r) => play(String(r.audio))} />
            </section>
          ))}
        </details>
      )}
      {gender && (
        <p className="muted small">
          The tutor talks to you as {gender === 'male' ? 'a man' : gender === 'female' ? 'a woman' : 'either'}.{' '}
          <button className="link" onClick={() => setGender('')}>
            Change
          </button>
        </p>
      )}
    </main>
  )
}

/** A verb's forms by person; tap a row to hear it. What changes from person to person is bold. */
function FormTable(props: { title: string; rows: FormRow[]; notes: string; onPlay: (row: FormRow) => void }) {
  return (
    <>
      <h2>{props.title}</h2>
      <table className="forms">
        <tbody>
          {props.rows.map((r, i) => (
            <tr key={i} onClick={() => props.onPlay(r)}>
              <td className="who">
                {r.who}
                {r.who_es && <span className="muted"> ({r.who_es})</span>}
              </td>
              <td className="es">
                {r.parts.map((p, j) => (p.strong ? <strong key={j}>{p.text}</strong> : <span key={j}>{p.text}</span>))}{' '}
                <span className="muted">🔊</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {props.notes && <p className="notes">{props.notes}</p>}
    </>
  )
}

interface UnitGroup {
  id: number
  title: string
  lessons: LessonInfo[]
}

/** Lessons grouped by unit, in order; titles from the course outline. */
function unitGroups(lessons: LessonInfo[], units: UnitInfo[]): UnitGroup[] {
  const groups: UnitGroup[] = []
  for (const l of lessons) {
    let g = groups.find((x) => x.id === l.unit)
    if (!g) {
      g = { id: l.unit, title: units.find((u) => u.id === l.unit)?.title ?? '', lessons: [] }
      groups.push(g)
    }
    g.lessons.push(l)
  }
  return groups
}

function LessonList(props: {
  lessons: LessonInfo[]
  next: LessonInfo | undefined
  onStart: (id: number, fresh?: boolean) => void
}) {
  const { next } = props
  return (
    <ol className="lessons">
      {props.lessons.map((l) => (
        <li key={l.id} className={l === next ? 'next' : l.status}>
          <div>
            <strong>
              {l.label ?? l.id}. {l.title}
            </strong>
            {!l.extra && <span className="muted"> · {l.items} new</span>}
            {l.status === 'done' && <span className="badge">done</span>}
            {l === next && <div className="goals">{l.goals.join(' · ')}</div>}
          </div>
          {l.partway ? (
            <div className="row">
              <button onClick={() => props.onStart(l.id, true)}>Start over</button>
              <button className="primary" onClick={() => props.onStart(l.id)}>
                Continue
              </button>
            </div>
          ) : (
            <button className={l === next ? 'primary' : ''} onClick={() => props.onStart(l.id)}>
              {l.status === 'done' ? 'Redo' : 'Start'}
            </button>
          )}
        </li>
      ))}
    </ol>
  )
}

// --- one lesson ------------------------------------------------------------------------

/** The model answer's clip: for a dialogue turn it comes after the other speaker's line. */
const modelAudio = (s: Step) => (isLine(s.kind) ? s.audio[s.audio.length - 1] : s.audio[0])
/** The other speaker's line before a dialogue turn, if there is one. */
const partnerAudio = (s: Step) => (isLine(s.kind) && s.lines.length ? s.audio[0] : undefined)

const SPEECH_INSTRUCTION: Record<string, string> = {
  count_words: 'How many words do you hear?',
  spot: 'Which phrase is in it?',
  repeat: 'Say back exactly what you heard.',
}

function Lesson({ first, onExit }: { first: Step; onExit: () => void }) {
  const [step, setStep] = useState(first)
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [pending, setPending] = useState<Step | null>(null) // next step, shown after Continue
  const [readyFor, setReadyFor] = useState(0) // id of the step whose prompt audio has finished
  const [recording, setRecording] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [showText, setShowText] = useState(false) // dialogue: text hidden on the first listen
  const [typed, setTyped] = useState('') // type step: the answer box
  const [asking, setAsking] = useState<false | 'ask' | 'why'>(false) // the Ask panel is open (why: after a miss)
  const [help, setHelp] = useState({ step: 0, level: 0 }) // chat: 1 English idea, 2 also the Spanish
  const [drilling, setDrilling] = useState<{ word: string; weak: number; tip: string } | null>(null) // syllable help open
  const hint = help.step === step.id ? help.level : 0
  const typeBox = useRef<HTMLInputElement>(null)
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
      if (step.kind === 'listen' || step.kind === 'dialogue') await playAll(step.audio, cancelled)
      else if (['say', 'drill', 'hear', 'speech', 'chat', 'fix', 'spell', 'who'].includes(step.kind) && step.audio[0])
        await play(step.audio[0])
      else if (partnerAudio(step)) await play(partnerAudio(step)!)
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
    if (step.kind === 'listen' || step.kind === 'dialogue') playAll(step.audio, () => playToken.current !== token)
    else if ((isRecall(step.kind) || step.kind === 'type' || step.kind === 'read') && !pending && !feedback?.heardAnswer)
      return // the answer: only via "Hear it", or after answering
    else if (isLine(step.kind) && !pending && !feedback?.heardAnswer) {
      const p = partnerAudio(step) // before answering, replay only the other speaker
      if (p) play(p)
    } else if (modelAudio(step)) play(modelAudio(step))
  }, [step, pending, feedback])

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
        verdict: 'wrong', heard: '', expected: step.es,
        note: '', differing: [], retry: false,
        revealed: true, rating: ['hear', 'read', 'recall', 'mix', 'type'].includes(step.kind) ? 'again' : '', pron: null,
      })
      setPending(next)
      if (modelAudio(step)) play(modelAudio(step))
    })

  // "Why?" after a miss: once the answer is final (not before a retry, which it would give away).
  const canWhy =
    !!feedback && !feedback.practice && !feedback.retry && feedback.verdict !== 'chat' &&
    (['wrong', 'near_miss', 'alternative'].includes(feedback.verdict) || feedback.revealed)

  // After a try on a recall step: hear the answer, then say it (counts as not remembered).
  const canHear =
    (isRecall(step.kind) || isLine(step.kind)) && !pending && !!feedback?.retry && feedback.verdict !== 'unclear'
  const hearAnswer = () =>
    run(async () => {
      await api.hearAnswer(step)
      setFeedback((f) => (f ? { ...f, note: 'Listen, then say it.', heardAnswer: true } : f))
      const clip = modelAudio(step)
      if (clip) play(clip).then(() => (promptEnd.current = performance.now()))
    })

  const choose = (i: number) => {
    if (!step.choices.length || pending || busy) return
    const latency = Math.max(0, performance.now() - promptEnd.current)
    run(async () => {
      const r = await api.choose(step, i, latency)
      setFeedback({ ...r.feedback, canUndo: r.can_undo })
      setPending(r.step)
      if (step.audio[0]) play(step.audio[0])
    })
  }

  // "Oops, wrong button": take back a wrong pick and choose again.
  const undo = () => {
    if (!pending || !feedback?.canUndo || busy) return
    run(async () => {
      const { step: again } = await api.undo(pending)
      setFeedback(null)
      setPending(null)
      setStep(again)
    })
  }

  const submitTyped = () => {
    if (!isTyped(step.kind) || pending || busy) return
    const latency = Math.max(0, performance.now() - promptEnd.current)
    run(async () => {
      const r = await api.type(step, typed, latency)
      setFeedback(r.feedback)
      if (r.feedback.retry) {
        promptEnd.current = performance.now()
        requestAnimationFrame(() => typeBox.current?.select())
        return
      }
      setPending(r.step)
      if (modelAudio(step)) play(modelAudio(step))
    })
  }

  const proceed = () => {
    if (!pending) return
    setFeedback(null)
    setStep(pending)
    setPending(null)
    setShowText(false)
    setTyped('')
  }

  useEffect(() => {
    if (isTyped(step.kind)) typeBox.current?.focus()
  }, [step])

  // --- the end-of-lesson conversation ---------------------------------------------------
  const chatOpen = step.kind === 'chat' && !step.chat?.ended
  const [thinking, setThinking] = useState(false) // chat: waiting for the character's reply
  const slower = async () => {
    try {
      const { audio } = await api.chatSlow(step)
      playToken.current++
      await play(audio)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }
  const redo = () =>
    run(async () => {
      setFeedback(null)
      setStep((await api.chatRedo(step)).step)
    })
  const skipChat = () =>
    run(async () => {
      setFeedback(null)
      setStep((await api.skip(step)).step)
    })

  // --- recording -------------------------------------------------------------------
  const speakable =
    step.kind === 'say' || step.kind === 'drill' || isRecall(step.kind) || isLine(step.kind) ||
    step.kind === 'fix' || chatOpen ||
    (step.kind === 'speech' && step.task === 'repeat')
  const answering = speakable && !busy // after an answer (pending), speaking is practice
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
    if (pending) {
      // "Say it again": checked and scored, but changes nothing.
      await run(async () => setFeedback({ ...(await api.practice(step, blob)).feedback, practice: true }))
      return
    }
    if (step.kind === 'chat') {
      setThinking(true)
      await run(async () => {
        const r = await api.chat(step, blob).finally(() => setThinking(false))
        if (r.feedback.retry) {
          setFeedback(r.feedback)
          return
        }
        setFeedback(null)
        setStep(r.step) // the reply plays as the new step appears
      })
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
      if ((isRecall(step.kind) || isLine(step.kind) || r.feedback.revealed) && modelAudio(step))
        play(modelAudio(step))
    })
  }

  // Keyboard: hold Space to speak, Enter to go on, R to replay.
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.repeat || asking || drilling || step.kind === 'word' || step.kind === 'text') return // own keys
      if ((e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) && !e.target.disabled)
        return // typing an answer
      if (e.code === 'Space') {
        e.preventDefault()
        startRecording()
      } else if (e.code === 'Enter') {
        if (pending && !recording && !busy) proceed()
        else if ((['listen', 'intro', 'dialogue', 'sound', 'pattern'].includes(step.kind) || (step.kind === 'chat' && step.chat?.ended)) && !busy)
          advance()
      } else if (e.code === 'Slash' && e.shiftKey) {
        e.preventDefault()
        setAsking('ask')
      } else if (e.code === 'KeyW' && canWhy) {
        setAsking('why')
      } else if (e.code === 'KeyU') {
        undo()
      } else if (e.code === 'KeyR') {
        if (canHear) hearAnswer()
        else replay()
      }
      else if (/^Digit[1-9]$/.test(e.code) && step.choices.length) {
        const i = Number(e.code.slice(5)) - 1
        if (i < step.choices.length) choose(i)
      }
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
        <header>
          <span />
          <span />
          <button className="link ask-link" onClick={() => setAsking('ask')}>
            Ask
          </button>
        </header>
        {asking && <AskPanel step={step} feedback={null} onClose={() => setAsking(false)} />}
        <h1>¡Muy bien!</h1>
        <p>
          {s.practice ? (
            'Practice round done.'
          ) : s.sounds ? (
            <>
              Lesson 0, <em>{s.title}</em>, is done. Come back to it any time.
            </>
          ) : (
            <>
              Lesson {s.lesson_id}, <em>{s.title}</em>, is done.
            </>
          )}
        </p>
        <ul className="summary">
          {s.new_items > 0 && !s.sounds && <li>{s.new_items} new phrases</li>}
          {s.said_total > 0 && (
            <li>
              Repeated correctly: {s.said_correctly} of {s.said_total}
            </li>
          )}
          {!s.sounds && (
            <li>
              Remembered on the first try in the {s.practice ? 'practice' : s.new_items > 0 ? 'mixed review' : 'recall round'}:{' '}
              {s.first_try} of{' '}
              {s.recalled}
            </li>
          )}
          {s.heard_total > 0 && (
            <li>
              Understood by ear on the first try: {s.understood} of {s.heard_total}
            </li>
          )}
          {s.speech_total > 0 && (
            <li>
              Natural-speed lines right on the first try: {s.speech_ok} of {s.speech_total}
            </li>
          )}
          {s.turns_total > 0 && (
            <li>
              Your lines in the conversation, first try: {s.turns_ok} of {s.turns_total}
            </li>
          )}
          {!!s.typed_total && (
            <li>
              Typed right on the first try: {s.typed_ok} of {s.typed_total}
            </li>
          )}
          {!!s.read_total && (
            <li>
              Read and understood on the first try: {s.read_ok} of {s.read_total}
            </li>
          )}
          {!!s.chat_turns && <li>Talked with the tutor: {s.chat_turns} turns</li>}
          {!!s.build_total && (
            <li>
              Your own sentences, first try: {s.build_ok} of {s.build_total}
            </li>
          )}
          {!!s.who_total && (
            <li>
              Who is it? Right by ear: {s.who_ok} of {s.who_total}
            </li>
          )}
          {!!s.person_total && (
            <li>
              Changed the person, first try: {s.person_ok} of {s.person_total}
            </li>
          )}
          {!!s.situations_total && (
            <li>
              Situations: {s.situations_ok} of {s.situations_total} fit
            </li>
          )}
          {!!s.swap_total && (
            <li>
              The other speakers' lines, first try: {s.swap_ok} of {s.swap_total}
            </li>
          )}
          {!!s.fix_total && (
            <li>
              Takeaways said right on the first try: {s.fix_ok} of {s.fix_total}
            </li>
          )}
          {s.practise_more.length > 0 && <li>Coming back soon: {s.practise_more.join(', ')}</li>}
        </ul>
        {!s.practice && !s.sounds && <TutorNoteCard sid={step.session_id} />}
        {s.culture_note && (
          <section className="card culture">
            <p className="instruction">Venezuela note</p>
            <p>{s.culture_note}</p>
          </section>
        )}
        <button className="primary big" onClick={onExit}>
          Back to lessons
        </button>
      </main>
    )
  }

  if (step.kind === 'intro') {
    return (
      <main className="lesson">
        <header>
          <button className="link" onClick={onExit}>
            ← Lessons
          </button>
          <span className="phase">{step.phase_title}</span>
          <button className="link ask-link" onClick={() => setAsking('ask')}>
            Ask
          </button>
        </header>
        {asking && <AskPanel step={step} feedback={null} onClose={() => setAsking(false)} />}
        <section className="card intro">
          <h1>{step.en}</h1>
          {step.summary?.for_today && (
            <p className="praise-box">
              From your last lesson: {step.summary.for_today}
              {step.summary.drill && ` We'll start with a short practice of the ${step.summary.drill} sound.`}
            </p>
          )}
          {step.goals.length > 0 && (
            <>
              <p className="instruction">{step.phase_title === 'Practice' ? 'In this round:' : "Today you'll learn to:"}</p>
              <ul className="goals-list">
                {step.goals.map((g) => (
                  <li key={g}>{g}</li>
                ))}
              </ul>
            </>
          )}
          {step.notes && (
            <>
              <p className="instruction">Sound of the day</p>
              <p>{step.notes}</p>
              <div className="examples">
                {step.examples.map((w, i) => (
                  <button key={w} onClick={() => step.audio[i] && play(step.audio[i])}>
                    🔊 <span className="es">{w}</span>
                  </button>
                ))}
              </div>
            </>
          )}
        </section>
        {error && <p className="error">{error}</p>}
        <div className="controls">
          <button className="primary big" disabled={busy} onClick={advance}>
            Start
          </button>
        </div>
        <p className="keys muted">Keys: Enter to start</p>
      </main>
    )
  }

  if (step.kind === 'sound') {
    return (
      <main className="lesson">
        <header>
          <button className="link" onClick={onExit}>
            ← Lessons
          </button>
          <span className="phase">
            {step.phase_title} · {step.position} of {step.total}
          </span>
          <button className="link ask-link" onClick={() => setAsking('ask')}>
            Ask
          </button>
        </header>
        {asking && <AskPanel step={step} feedback={null} onClose={() => setAsking(false)} />}
        <section className="card intro sound">
          <h1 className="es">{step.en}</h1>
          {step.notes && <p>{step.notes}</p>}
          <p className="instruction">Tap to hear{step.item_id === 'names' ? ' each name' : ': the sound on its own, then in words'}:</p>
          <div className={step.item_id === 'names' ? 'examples alphabet' : 'examples'}>
            {step.examples.map((w, i) => (
              <button key={w} onClick={() => step.audio[i] && play(step.audio[i])}>
                🔊 <span className="es">{w}</span>
              </button>
            ))}
          </div>
        </section>
        {error && <p className="error">{error}</p>}
        <div className="controls">
          <button className="primary big" disabled={busy} onClick={advance}>
            {step.item_id === 'names' ? 'Say them' : 'Say the words'}
          </button>
        </div>
        <p className="keys muted">Keys: Enter to go on</p>
      </main>
    )
  }

  if (step.kind === 'text' && step.chat) {
    return (
      <main className="lesson">
        <header>
          <button className="link" onClick={onExit}>
            ← Lessons
          </button>
          <span className="phase">
            {step.phase_title} · {step.position} of {step.total}
          </span>
          <button className="link ask-link" onClick={() => setAsking('ask')}>
            Ask
          </button>
        </header>
        {asking && <AskPanel step={step} feedback={null} onClose={() => setAsking(false)} />}
        <TextChat key={step.session_id} step={step} onStep={setStep} onDone={advance} onSkip={skipChat} busy={busy} />
        {error && <p className="error">{error}</p>}
      </main>
    )
  }

  if (drilling || step.kind === 'word') {
    const word = drilling ? drilling.word : step.es
    return (
      <main className="lesson">
        <header>
          <button className="link" onClick={onExit}>
            ← Lessons
          </button>
          <span className="phase">
            {drilling ? 'Syllable help' : `${step.phase_title} · ${step.position} of ${step.total}`}
          </span>
          <span />
        </header>
        <WordPractice
          key={drilling ? `${word}-${drilling.weak}` : step.id}
          sid={step.session_id}
          word={word}
          weak={drilling?.weak ?? 0}
          pieces={drilling ? undefined : step.pieces}
          tip={drilling ? drilling.tip : step.notes}
          doneLabel={drilling ? 'Back to the lesson' : 'Next'}
          busy={busy}
          onDone={drilling ? () => setDrilling(null) : advance}
        />
        {error && <p className="error">{error}</p>}
      </main>
    )
  }

  const hideSpanish = (isRecall(step.kind) || isTyped(step.kind)) && !feedback?.revealed && !pending
  return (
    <main className="lesson">
      <header>
        <button className="link" onClick={onExit}>
          ← Lessons
        </button>
        <span className="phase">
          {step.phase_title} · {step.position} of {step.total}
        </span>
        <button className="link ask-link" onClick={() => setAsking('ask')}>
          Ask
        </button>
      </header>
      {asking && (
        <AskPanel step={step} feedback={feedback} why={asking === 'why'} onClose={() => setAsking(false)} />
      )}

      {step.kind === 'speech' ? (
        <section className="card">
          <p className="instruction">{SPEECH_INSTRUCTION[step.task] ?? 'Listen.'}</p>
          {pending ? (
            <>
              <h2 className="es big">{step.es}</h2>
              {step.notes && <p className="notes">{step.notes}</p>}
            </>
          ) : (
            <h2 className="big">🔊</h2>
          )}
        </section>
      ) : step.kind === 'dialogue' ? (
        <section className="card dialogue">
          <p className="instruction">{step.notes}</p>
          {showText ? (
            <ol className="lines">
              {step.lines.map((l, i) => (
                <li key={i} className={l.you ? 'you' : ''}>
                  <span className="speaker">{l.you ? 'You' : l.speaker}</span>
                  <span className="es">{l.es}</span>
                  <span className="en">{l.en}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p>Listen to the whole conversation first, without the words. Then show the text and listen again.</p>
          )}
        </section>
      ) : step.kind === 'chat' && step.chat ? (
        <section className="card dialogue chat">
          {step.notes && <p className="muted">{step.notes}</p>}
          {step.chat.task && (
            <p className="instruction">
              Talk with {step.chat.character}. Your goal: {step.chat.task}
            </p>
          )}
          <ol className="lines">
            {step.lines.map((l, i) => (
              <li key={i} className={l.you ? 'you' : ''}>
                <span className="speaker">{l.you ? 'You (as heard)' : l.speaker}</span>
                {l.you || showText ? (
                  <>
                    <span className="es">{l.es}</span>
                    {!l.you && <span className="en">{l.en}</span>}
                  </>
                ) : (
                  <span className="muted">🔊 {i === step.lines.length - 1 ? 'listen' : '…'}</span>
                )}
              </li>
            ))}
          </ol>
          {thinking && chatOpen && <p className="muted thinking">{step.chat.character} is thinking…</p>}
          {step.chat.new_word && <p className="notes">New word: {step.chat.new_word}</p>}
          {chatOpen && hint > 0 && (
            <p className="hint">
              💡 {step.chat.hint_en}
              {hint > 1 && step.chat.hint_es && (
                <>
                  <br />
                  <span className="es">{step.chat.hint_es}</span>
                </>
              )}
            </p>
          )}
          {step.chat.ended && <p className="instruction">That's the end of the conversation. ¡Chévere!</p>}
        </section>
      ) : step.kind === 'fix' && step.chat ? (
        <section className="card">
          {step.chat.well_done && <p className="praise">👍 {step.chat.well_done}</p>}
          {step.chat.said && (
            <p className="muted">
              You said: <s className="es">{step.chat.said}</s>
            </p>
          )}
          <p className="instruction">Better:</p>
          <h2 className="es big">{step.es}</h2>
          {step.en && <p className="en">{step.en}</p>}
          {step.notes && <p className="notes">{step.notes}</p>}
          {!pending && <p className="instruction">Listen, then hold the button and say it.</p>}
        </section>
      ) : step.kind === 'pattern' ? (
        <section className="card pattern">
          <p className="instruction">Who? Tap a row to hear it.</p>
          <FormTable title={step.en} rows={step.table} notes={step.notes} onPlay={(r) => play(step.audio[Number(r.audio)])} />
        </section>
      ) : step.kind === 'who' ? (
        <section className="card">
          <p className="instruction">Who is it about? Listen to the verb's ending.</p>
          {pending ? (
            <>
              <h2 className="es big">{step.es}</h2>
              <p className="en">{step.en}</p>
              {step.notes && <p className="notes">{step.notes}</p>}
            </>
          ) : (
            <h2 className="big">🔊</h2>
          )}
        </section>
      ) : step.kind === 'person' ? (
        <section className="card">
          <p className="instruction">Change the person. Say it in Spanish:</p>
          <h2 className="en big">{step.en}</h2>
          {step.task && <p className="muted">You know: <span className="es">{step.task}</span></p>}
          {(pending || feedback?.revealed) && <p className="es">{step.es}</p>}
          {(pending || feedback?.revealed) && step.notes && <p className="notes">{step.notes}</p>}
        </section>
      ) : step.kind === 'build' ? (
        <section className="card">
          <p className="instruction">{step.phase_title === 'Spelling' ? 'Spell it out loud, letter by letter:' : 'Make your own. Say it in Spanish:'}</p>
          <h2 className="en big">{step.en}</h2>
          {step.task && <p className="muted">Pattern: {step.task}</p>}
          {(pending || feedback?.revealed) && <p className="es">{step.es}</p>}
          {(pending || feedback?.revealed) && step.notes && <p className="notes">{step.notes}</p>}
        </section>
      ) : step.kind === 'situation' ? (
        <section className="card">
          <p className="instruction">What would you say?</p>
          <h2 className="en big">{step.en}</h2>
          {(pending || feedback?.revealed) && <p className="es">{step.es}</p>}
          {(pending || feedback?.revealed) && step.notes && <p className="notes">{step.notes}</p>}
        </section>
      ) : step.kind === 'cando' ? (
        <CanDo step={step} busy={busy} onDone={(ratings) => run(async () => setStep((await api.cando(step, ratings)).step))} />
      ) : isLine(step.kind) ? (
        <section className="card dialogue">
          <p className="muted">{step.notes}</p>
          {step.lines.map((l, i) => (
            <p key={i} className="partner">
              <span className="speaker">{l.speaker}</span> <span className="es">{l.es}</span>
              <br />
              <span className="en">{l.en}</span>
            </p>
          ))}
          <p className="instruction">
            {step.kind === 'swap' ? `Now you're ${step.task}. Say their line in Spanish:` : 'Your line. Say it in Spanish:'}
          </p>
          <h2 className="en big">{step.en}</h2>
          {(pending || feedback?.revealed) && <p className="es">{step.es}</p>}
        </section>
      ) : isTyped(step.kind) ? (
        <section className="card">
          {step.kind === 'spell' ? (
            <>
              <p className="instruction">Listen to the letters, then type the word:</p>
              <button onClick={replay}>🔊 Spell it again</button>
            </>
          ) : (
            <>
              <p className="instruction">Type it in Spanish, the way you'd text it:</p>
              <h2 className="en big">{step.en}</h2>
            </>
          )}
          {!hideSpanish && <p className="es">{step.es}</p>}
          <form
            className="type-form"
            onSubmit={(e) => {
              e.preventDefault()
              submitTyped()
            }}
          >
            <input
              ref={typeBox}
              className="es"
              lang="es"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              disabled={!!pending || busy}
              autoComplete="off"
              autoCorrect="off"
              autoCapitalize="off"
              spellCheck={false}
              enterKeyHint="done"
              aria-label="Your answer in Spanish"
            />
            {!pending && (
              <button className="primary" disabled={busy || !typed.trim()}>
                Check
              </button>
            )}
          </form>
          {!pending && <p className="muted">Accents are optional: you'll see where they go.</p>}
        </section>
      ) : step.kind === 'read' ? (
        <section className="card">
          <p className="instruction">What does this mean?</p>
          <h2 className="es big">{step.es}</h2>
          {pending && <p className="en">{step.en}</p>}
        </section>
      ) : step.kind === 'hear' ? (
        <section className="card">
          <p className="instruction">What does this mean?</p>
          {pending ? (
            <>
              <h2 className="es big">{step.es}</h2>
              <p className="en">{step.en}</p>
            </>
          ) : (
            <h2 className="big">🔊</h2>
          )}
        </section>
      ) : (
      <section className="card">
        {isRecall(step.kind) && <p className="instruction">Say it in Spanish:</p>}
        {isRecall(step.kind) ? <h2 className="en big">{step.en}</h2> : <h2 className="es big">{step.es}</h2>}
        {!isRecall(step.kind) && <p className="en">{step.en}</p>}
        {!hideSpanish && isRecall(step.kind) && <p className="es">{step.es}</p>}
        {step.notes && !isRecall(step.kind) && <p className="notes">{step.notes}</p>}
        {step.kind === 'listen' && (
          <p className="instruction">Just listen: no need to speak yet. You'll hear it in three voices.</p>
        )}
        {(step.kind === 'say' || step.kind === 'drill') && (
          <p className="instruction">Listen, then hold the button and say it.</p>
        )}
      </section>
      )}

      {feedback && (
        <FeedbackPanel
          fb={feedback}
          typed={isTyped(step.kind)}
          onWhy={canWhy ? () => setAsking('why') : undefined}
          onPractise={(word, weak) => {
            stopPlayback()
            playToken.current++
            setDrilling({ word, weak, tip: feedback.pron?.tip ?? '' })
          }}
        />
      )}
      {error && <p className="error">{error}</p>}

      <div className="controls">
        {step.kind === 'listen' && (
          <>
            <div className="row">
              <button onClick={replay}>Play again</button>
              {step.slow_audio && (
                <button
                  onClick={() => {
                    ++playToken.current // stop the three-voice playback
                    stopPlayback()
                    play(step.slow_audio!)
                  }}
                >
                  Slower
                </button>
              )}
            </div>
            <button className="primary" disabled={busy || !ready} onClick={advance}>
              Next
            </button>
          </>
        )}

        {step.kind === 'pattern' && (
          <button className="primary" disabled={busy} onClick={advance}>
            Next
          </button>
        )}

        {step.kind === 'dialogue' && (
          <>
            <div className="row">
              <button onClick={replay}>Play again</button>
              <button onClick={() => setShowText((v) => !v)}>{showText ? 'Hide text' : 'Show text'}</button>
            </div>
            <button className="primary" disabled={busy || !ready} onClick={advance}>
              Next
            </button>
          </>
        )}

        {step.kind === 'chat' && step.chat?.ended && (
          <>
            <div className="row">
              <button onClick={replay}>Play again</button>
              <button onClick={() => setShowText((v) => !v)}>{showText ? 'Hide text' : 'Show text'}</button>
            </div>
            <button className="primary big" disabled={busy} onClick={advance}>
              {busy ? 'Getting your takeaways…' : 'Continue'}
            </button>
          </>
        )}

        {step.choices.length > 0 && !pending && (
          <>
            <div className="choices">
              {step.choices.map((c, i) => (
                <button key={i} className="choice" disabled={busy || !ready} onClick={() => choose(i)}>
                  <span className="muted">{i + 1}</span> {c}
                </button>
              ))}
            </div>
            <div className="row">
              {step.kind !== 'read' && <button onClick={replay}>Play again</button>}
              <button disabled={busy} onClick={giveUp}>
                I don't know
              </button>
            </div>
          </>
        )}

        {isTyped(step.kind) && !pending && (
          <div className="row">
            <button disabled={busy} onClick={giveUp}>
              I don't know
            </button>
          </div>
        )}

        {pending && feedback?.canUndo && (
          <button className="link oops" disabled={busy} onClick={undo}>
            Oops, wrong button: let me choose again
          </button>
        )}

        {pending && speakable && step.kind !== 'fix' && (
          <TalkButton
            label="Say it again"
            secondary
            busy={busy}
            recording={recording}
            onStart={startRecording}
            onStop={stopRecording}
          />
        )}
        {pending && (
          <button className="primary big" disabled={busy || recording} onClick={proceed}>
            Continue
          </button>
        )}

        {speakable && !pending && (
          <>
            <TalkButton
              label="Hold to speak"
              busy={busy}
              recording={recording}
              onStart={startRecording}
              onStop={stopRecording}
            />
            <div className="row wrap">
              {['say', 'drill', 'fix'].includes(step.kind) && <button onClick={replay}>Hear it again</button>}
              {chatOpen && step.chat && (
                <>
                  <button onClick={replay}>Play again</button>
                  <button onClick={slower}>
                    Slower
                  </button>
                  <button onClick={() => setShowText((v) => !v)}>{showText ? 'Hide text' : 'Show text'}</button>
                  <button disabled={hint >= (step.chat.hint_es ? 2 : 1)} onClick={() => setHelp({ step: step.id, level: hint + 1 })}>
                    {hint === 0 ? 'Help' : 'Show the Spanish'}
                  </button>
                  {step.chat.can_redo && (
                    <button disabled={busy} onClick={redo}>
                      That's not what I said
                    </button>
                  )}
                  <button disabled={busy} onClick={skipChat}>
                    Skip the conversation
                  </button>
                </>
              )}
              {(step.kind === 'speech' || (isLine(step.kind) && step.lines.length > 0)) && (
                <button onClick={replay}>Play again</button>
              )}
              {canHear && (
                <button disabled={busy} onClick={hearAnswer}>
                  {feedback?.heardAnswer ? 'Hear it again' : 'Hear it'}
                </button>
              )}
              {(isRecall(step.kind) || isLine(step.kind) || step.kind === 'speech') && (
                <button disabled={busy} onClick={giveUp}>
                  Show me
                </button>
              )}
            </div>
          </>
        )}
      </div>
      <p className="keys muted">
        {pending && speakable
          ? 'Keys: Enter to continue · hold Space to say it again · R to replay'
          : pending && feedback?.canUndo
          ? 'Keys: Enter to continue · U for wrong button · R to replay'
          : pending
          ? 'Keys: Enter to continue · R to replay'
          : isTyped(step.kind)
          ? 'Keys: Enter to check'
          : step.kind === 'cando'
          ? ''
          : step.kind === 'chat' && step.chat?.ended
          ? 'Keys: Enter to continue · R to replay'
          : step.kind === 'listen' || step.kind === 'dialogue'
            ? 'Keys: Enter for next · R to replay'
            : step.kind === 'pattern'
            ? 'Keys: Enter for next'
            : step.choices.length
            ? step.kind === 'read' ? `Keys: 1-${step.choices.length} to choose` : `Keys: 1-${step.choices.length} to choose · R to replay`
            : 'Keys: hold Space to speak · R to replay'}
        {canWhy && ' · W for why'}
      </p>
    </main>
  )
}

function AskPanel(props: { step: Step | null; feedback: Feedback | null; why?: boolean; onClose: () => void }) {
  const { step, feedback, onClose } = props
  const [question, setQuestion] = useState('')
  const [asked, setAsked] = useState('')
  const [answer, setAnswer] = useState<TutorAnswer | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })

  const ask = async (q: string, why = false) => {
    setBusy(true)
    setError('')
    try {
      setAnswer(await (step ? api.ask(step, q, feedback, why) : api.askAnywhere(q)))
      setAsked(why ? 'Why?' : q)
      setQuestion('')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
      box.current?.focus()
    }
  }
  const askRef = useRef(ask)
  useEffect(() => {
    askRef.current = ask
  })
  const startWithWhy = useRef(!!props.why)

  useEffect(() => {
    stopPlayback() // once, on opening
    box.current?.focus()
    if (startWithWhy.current) askRef.current('', true)
    const esc = (e: KeyboardEvent) => e.code === 'Escape' && close.current()
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [])

  const send = () => {
    const q = question.trim()
    if (!q || busy) return
    ask(q)
  }

  return (
    <section className="card ask" aria-label="Ask the tutor">
      <p className="instruction">
        Ask the tutor anything {step ? 'about this lesson' : 'about Spanish'}, in English.
      </p>
      {busy && !answer && <p className="muted thinking">Thinking…</p>}
      {answer && (
        <div className="answer">
          <p className="muted">“{asked}”</p>
          <p>{answer.answer}</p>
          {answer.examples.length > 0 && (
            <div className="examples">
              {answer.examples.map((ex, i) => (
                <button key={i} onClick={() => ex.audio && play(ex.audio)} disabled={!ex.audio}>
                  🔊 <span className="es">{ex.es}</span> <span className="en">{ex.en}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          send()
        }}
      >
        <textarea
          ref={box}
          rows={2}
          value={question}
          maxLength={500}
          placeholder={answer ? 'Ask something else…' : 'e.g. Why “estás” and not “eres”?'}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              send()
            }
          }}
        />
        {error && <p className="error">{error}</p>}
        <div className="row">
          <button className="primary" disabled={busy || !question.trim()}>
            {busy ? 'Thinking…' : 'Ask'}
          </button>
          <button type="button" onClick={onClose}>
            Back to the lesson
          </button>
        </div>
      </form>
    </section>
  )
}

/** The tutor's note on the lesson just finished (and the unit report after a review lesson). */
function TutorNoteCard({ sid }: { sid: number }) {
  const [note, setNote] = useState<LessonNote | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    api.note(sid).then(setNote, (e) => setError(e instanceof Error ? e.message : String(e)))
  }, [sid])
  if (error) return <p className="muted">No note from the tutor this time ({error}).</p>
  if (!note) return <p className="muted thinking">The tutor is writing a note on this lesson…</p>
  return (
    <section className="card note">
      <p className="instruction">From the tutor</p>
      <p>{note.note}</p>
      <p>
        <strong>Next time:</strong> {note.for_tomorrow}
      </p>
      {note.report && (
        <div className="report">
          <p className="instruction">Unit review</p>
          <p>{note.report.summary}</p>
          {note.report.sticking.length > 0 && <p>Sticking: {note.report.sticking.join(' · ')}</p>}
          {note.report.struggling.length > 0 && <p>Not yet: {note.report.struggling.join(' · ')}</p>}
          {note.report.suggestions.length > 0 && (
            <ul>
              {note.report.suggestions.map((x, i) => (
                <li key={i}>
                  <strong>{x.change}</strong> {x.why}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}

function TalkButton(props: {
  label: string
  secondary?: boolean
  busy: boolean
  recording: boolean
  onStart: () => void
  onStop: () => void
}) {
  return (
    <button
      className={`talk ${props.secondary ? 'secondary' : ''} ${props.recording ? 'on' : ''}`}
      disabled={props.busy}
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId)
        props.onStart()
      }}
      onPointerUp={props.onStop}
      onPointerCancel={props.onStop}
      onContextMenu={(e) => e.preventDefault()}
    >
      {props.busy ? 'Checking…' : props.recording ? 'Listening… release when done' : props.label}
    </button>
  )
}

// --- feedback --------------------------------------------------------------------------

const VERDICT_TEXT: Record<Feedback['verdict'], string> = {
  correct: '¡Eso! Correct.',
  near_miss: 'Almost.',
  wrong: 'Not quite.',
  unclear: "I didn't catch that.",
  alternative: 'Also right!',
  chat: '',
}

const CAN_DO_LABELS: [CanDoRating, string][] = [['yes', 'Yes'], ['mostly', 'Mostly'], ['not_yet', 'Not yet']]

/** Review lessons: the learner rates each can-do statement for the unit. */
function CanDo({ step, busy, onDone }: { step: Step; busy: boolean; onDone: (ratings: CanDoRating[]) => void }) {
  const [ratings, setRatings] = useState<(CanDoRating | null)[]>(() => step.goals.map(() => null))
  const done = ratings.every((r) => r !== null)
  return (
    <section className="card cando">
      <p className="instruction">Be honest: this tells the next unit what to work on.</p>
      {step.goals.map((g, i) => (
        <div key={g} className="cando-row">
          <p>{g}</p>
          <div className="row wrap">
            {CAN_DO_LABELS.map(([value, label]) => (
              <button
                key={value}
                className={ratings[i] === value ? 'primary' : ''}
                aria-pressed={ratings[i] === value}
                onClick={() => setRatings((rs) => rs.map((r, j) => (j === i ? value : r)))}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      ))}
      <button className="primary big" disabled={busy || !done} onClick={() => onDone(ratings as CanDoRating[])}>
        Continue
      </button>
    </section>
  )
}

/** A message with its short forms underlined; tap one to see it written out. */
function TextWithForms({ line }: { line: ChatLine }) {
  const [open, setOpen] = useState<string | null>(null)
  const forms = line.forms ?? []
  if (!forms.length) return <span className="es">{line.es}</span>
  const parts = line.es.split(/([^\p{L}]+)/u)
  return (
    <span className="es">
      {parts.map((p, i) => {
        const f = forms.find((x) => x.short.toLowerCase() === p.toLowerCase())
        if (!f) return <span key={i}>{p}</span>
        const shown = open === f.short || (f.new && open === null)
        return (
          <button key={i} className={`form ${f.new ? 'new' : ''}`} onClick={() => setOpen(open === f.short ? '' : f.short)}>
            {p}
            {shown && <span className="full"> = {f.full || 'laughing'}{f.new ? ' (new)' : ''}</span>}
          </button>
        )
      })}
    </span>
  )
}

/** The texting exercise: a WhatsApp-style chat with the lesson's character. You type;
 * short forms and missing accents are fine; a real mistake gets a "Better:" line. */
function TextChat(props: {
  step: Step
  busy: boolean
  onStep: (s: Step) => void
  onDone: () => void
  onSkip: () => void
}) {
  const { step, onStep, onDone, onSkip } = props
  const chat = step.chat!
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [help, setHelp] = useState({ turn: -1, level: 0 })
  const [meaning, setMeaning] = useState<number | null>(null) // a message showing its full form and meaning
  const box = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const hint = help.turn === chat.turn ? help.level : 0

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' })
    if (!chat.ended) box.current?.focus()
  }, [step, chat.ended])

  const send = async () => {
    const text = draft.trim()
    if (!text || busy || chat.ended) return
    setBusy(true)
    setError('')
    try {
      const r = await api.text(step, text)
      setDraft('')
      onStep(r.step)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="card texting">
        <p className="instruction">
          {chat.character} is texting you. Your goal: {chat.task} Write normally: short forms and missing accents are
          fine.
        </p>
        <div className="messages">
          {step.lines.map((l, i) => {
            const voice = l.voice !== undefined && l.voice >= 0
            return (
              <div key={i} className={`msg ${l.you ? 'you' : 'them'}`}>
                {voice ? (
                  <div className="bubble">
                    <button className="voice" onClick={() => play(step.audio[l.voice!])}>
                      ▶ Voice note
                    </button>
                    {l.answered ? <p className="es">{l.full}</p> : <p className="muted small">Text shown after you reply</p>}
                  </div>
                ) : (
                  <div className="bubble" onClick={() => !l.you && setMeaning(meaning === i ? null : i)}>
                    {l.you ? <span className="es">{l.es}</span> : <TextWithForms line={l} />}
                  </div>
                )}
                {!l.you && meaning === i && !voice && (
                  <p className="meaning">
                    <span className="es">{l.full}</span> · {l.en}
                  </p>
                )}
                {l.you && l.better && (
                  <p className="better">
                    Better: <span className="es">{l.better}</span>
                    {l.why && <span className="muted"> · {l.why}</span>}
                  </p>
                )}
              </div>
            )
          })}
          {busy && <p className="muted thinking">{chat.character} is typing…</p>}
          <div ref={end} />
        </div>
        {!chat.ended && <p className="muted small">Tap a message for its meaning.</p>}
        {!chat.ended && hint > 0 && (
          <p className="hint">
            💡 {chat.hint_en}
            {hint > 1 && chat.hint_es && (
              <>
                <br />
                <span className="es">{chat.hint_es}</span>
              </>
            )}
          </p>
        )}
        {chat.ended && <p className="instruction">That's the end of the chat. ¡Chévere!</p>}
      </section>
      {error && <p className="error">{error}</p>}
      <div className="controls">
        {chat.ended ? (
          <button className="primary big" disabled={props.busy} onClick={onDone}>
            Continue
          </button>
        ) : (
          <>
            <form
              className="compose"
              onSubmit={(e) => {
                e.preventDefault()
                send()
              }}
            >
              <textarea
                ref={box}
                rows={2}
                value={draft}
                maxLength={300}
                placeholder="Escribe…"
                disabled={busy}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    send()
                  }
                }}
              />
              <button className="primary" disabled={busy || !draft.trim()}>
                Send
              </button>
            </form>
            <div className="row wrap">
              <button disabled={hint >= (chat.hint_es ? 2 : 1)} onClick={() => setHelp({ turn: chat.turn ?? 0, level: hint + 1 })}>
                {hint === 0 ? 'Help' : 'Show the Spanish'}
              </button>
              <button disabled={busy || props.busy} onClick={onSkip}>
                Skip the chat
              </button>
            </div>
          </>
        )}
      </div>
      <p className="keys muted">{chat.ended ? '' : 'Keys: Enter to send · Shift+Enter for a new line'}</p>
    </>
  )
}

/** Syllable help: build a word up from its weak syllable (re, vere, chévere). Each piece
 * plays first; hold to say it; scored pieces show how each sound went. Nothing here
 * counts towards the schedule. */
function WordPractice(props: {
  sid: number
  word: string
  weak: number
  pieces?: WordPiece[]
  tip: string
  doneLabel: string
  busy: boolean
  onDone: () => void
}) {
  const { sid, word, weak, tip, doneLabel, onDone } = props
  const [pieces, setPieces] = useState<WordPiece[] | null>(props.pieces?.length ? props.pieces : null)
  const [i, setI] = useState(0)
  const [result, setResult] = useState<PronScore | 'unscored' | null>(null)
  const [tries, setTries] = useState(0)
  const [recording, setRecording] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const recorder = useRef(new Recorder())

  useEffect(() => {
    if (pieces) return
    api.wordPieces(sid, word, weak).then(
      (r) => setPieces(r.pieces),
      (e) => setError(e instanceof Error ? e.message : String(e)),
    )
  }, [sid, word, weak, pieces])

  const piece = pieces?.[i]
  useEffect(() => {
    if (piece) play(piece.audio)
    return () => stopPlayback()
  }, [piece])

  const last = !!pieces && i === pieces.length - 1
  const next = () => {
    if (busy || recording) return
    if (last || !pieces) return onDone()
    setResult(null)
    setTries(0)
    setI(i + 1)
  }
  const start = () => {
    if (!piece || busy || recorder.current.recording) return
    stopPlayback()
    recorder.current.start()
    setRecording(true)
  }
  const stop = async () => {
    if (!recorder.current.recording || !piece) return
    setRecording(false)
    const blob = await recorder.current.stop()
    if (!blob) return setError('Hold the button down while you speak.')
    setError('')
    setTries((t) => t + 1)
    if (!piece.scored) return setResult('unscored')
    setBusy(true)
    try {
      const { pron } = await api.wordScore(sid, piece.es, word, blob)
      setResult(pron ?? 'unscored')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  // Keys: hold Space to speak, Enter for the next piece, R to replay.
  const keys = useRef({ start, stop, next, replay: () => piece && play(piece.audio) })
  useEffect(() => {
    keys.current = { start, stop, next, replay: () => piece && play(piece.audio) }
  })
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.repeat) return
      if (e.code === 'Space') {
        e.preventDefault()
        keys.current.start()
      } else if (e.code === 'Enter') keys.current.next()
      else if (e.code === 'KeyR') keys.current.replay()
    }
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space') {
        e.preventDefault()
        keys.current.stop()
      }
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
    }
  }, [])

  const good = result !== null && result !== 'unscored' && result.close !== false
  return (
    <>
      <section className="card word-practice">
        <p className="instruction">Build “{word}” up from the hard part. Listen, then say each piece.</p>
        {pieces && (
          <p className="ladder es">
            {pieces.map((p, k) => (
              <span key={k} className={k === i ? 'now' : k < i ? 'done' : ''}>
                {p.es}
              </span>
            ))}
          </p>
        )}
        <h2 className="es big">{piece?.es ?? word}</h2>
        {tip && <p className="tip">{tip}</p>}
      </section>
      {result && (
        <section className={`feedback ${result === 'unscored' ? '' : good ? 'correct' : 'near_miss'}`}>
          {result === 'unscored' ? (
            <p>A sound this short can't be scored reliably: listen again, compare, and go on when it feels right.</p>
          ) : (
            <>
              <strong>{good ? '¡Eso! Close to the teacher.' : 'Not quite yet. Listen and try again.'}</strong>
              {result.words.map((w, k) => (w.sounds ? <SoundsLine key={k} w={w} /> : null))}
              {result.tip && !good && result.tip !== tip && <p className="tip">{result.tip}</p>}
              <p className="muted">
                Pronunciation {Math.round(result.overall)}
                {result.native !== null && ` (Paola scores ${Math.round(result.native)})`}
              </p>
            </>
          )}
        </section>
      )}
      {error && <p className="error">{error}</p>}
      <div className="controls">
        <TalkButton label={tries ? 'Hold to say it again' : 'Hold to say it'} busy={busy || !piece} recording={recording} onStart={start} onStop={stop} />
        <div className="row wrap">
          <button disabled={!piece} onClick={() => piece && play(piece.audio)}>
            Hear it again
          </button>
          <button disabled={!piece} onClick={() => piece && play(piece.slow)}>
            Slower
          </button>
        </div>
        <button className={tries ? 'primary big' : ''} disabled={busy || recording || props.busy} onClick={next}>
          {!pieces || last ? doneLabel : 'Next piece'}
        </button>
      </div>
      <p className="keys muted">Keys: hold Space to speak · Enter for {last ? doneLabel.toLowerCase() : 'the next piece'} · R to replay</p>
    </>
  )
}

/** The weak syllable to build a word up from: the weakest of the weak ones (the later on a tie). */
function weakSyllable(w: WordScore): number | null {
  if (!w.syllables || w.syllables.length < 2 || !w.sounds) return null
  let best: number | null = null
  let low = Infinity
  w.syllables.forEach((sy, k) => {
    if (!sy.weak) return
    const acc = Math.min(...w.sounds!.slice(sy.start, sy.end).map((x) => x.accuracy))
    if (acc <= low) {
      low = acc
      best = k
    }
  })
  return best
}

/** A word's sounds grouped by syllable (ché·ve·re), weak syllables and sounds marked. */
function SoundsLine({ w }: { w: WordScore }) {
  const seg = (x: NonNullable<WordScore['sounds']>[number], k: number) => (
    <span
      key={k}
      className={`seg ${x.weak ? 'weak' : ''}`}
      title={`${Math.round(x.accuracy)}${x.native !== null ? ` (Paola ${Math.round(x.native)})` : ''}`}
    >
      {x.letters}
    </span>
  )
  return (
    <p className="sounds es" aria-label={`Sounds in ${w.word}`}>
      {w.syllables && w.sounds
        ? w.syllables.map((sy, k) => (
            <span key={k} className={`syl ${sy.weak ? 'weak' : ''}`}>
              {w.sounds!.slice(sy.start, sy.end).filter((x) => x.letters).map(seg)}
            </span>
          ))
        : w.sounds!.filter((x) => x.letters).map(seg)}
    </p>
  )
}

function FeedbackPanel(props: {
  fb: Feedback
  typed?: boolean
  onWhy?: () => void
  onPractise?: (word: string, weak: number) => void
}) {
  const { fb, typed = false, onWhy, onPractise } = props
  const ok = fb.verdict === 'correct' || fb.verdict === 'alternative'
  return (
    <section className={`feedback ${fb.verdict}`}>
      {fb.practice && <span className="muted">Practice (doesn't count) · </span>}
      <strong>{fb.revealed && !ok ? 'Here it is:' : VERDICT_TEXT[fb.verdict]}</strong>
      {fb.revealed && <p className="es big">{fb.expected}</p>}
      {fb.heard && (
        <p>
          {typed ? 'You typed' : 'I heard'}: <span className="es">“{fb.heard}”</span>
        </p>
      )}
      {fb.note && <p>{fb.note}</p>}
      {fb.revealed && !ok && fb.rating === 'again' && <p className="muted">Listen, and it will come back later.</p>}
      {fb.pron && (
        <div className="pron">
          <div className="words">
            {fb.pron.words.map((w, i) => (
              <span key={i} className={`word ${w.accuracy >= 80 ? 'good' : w.accuracy >= 60 ? 'ok' : 'low'}`} title={`${Math.round(w.accuracy)}`}>
                {w.word}
              </span>
            ))}
          </div>
          {fb.pron.words
            .filter((w) => w.sounds?.some((x) => x.weak))
            .map((w, i) => (
              <SoundsLine key={i} w={w} />
            ))}
          {fb.pron.tip && <p className="tip">{fb.pron.tip}</p>}
          {onPractise &&
            fb.pron.words.map((w, i) => {
              const weak = weakSyllable(w)
              const word = w.word.toLowerCase().replace(/[^\p{L}]/gu, '')
              return weak === null || !word ? null : (
                <button key={i} className="practise-word" onClick={() => onPractise(word, weak)}>
                  Practise “{word}” syllable by syllable
                </button>
              )
            })}
          <p className="muted">
            Pronunciation {Math.round(fb.pron.overall)}
            {fb.pron.native !== null && ` (Paola scores ${Math.round(fb.pron.native)} on the same words)`}
          </p>
        </div>
      )}
      {onWhy && (
        <button className="why" onClick={onWhy}>
          Why?
        </button>
      )}
    </section>
  )
}
