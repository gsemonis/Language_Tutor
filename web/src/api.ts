// Types and calls for the Python server (langtutor/server/app.py).

export type StepKind =
  | 'intro' | 'listen' | 'say' | 'hear' | 'recall' | 'mix' | 'type' | 'read' | 'speech' | 'dialogue' | 'turn'
  | 'chat' | 'fix' | 'drill' | 'done' | 'situation' | 'swap' | 'cando' | 'build' | 'word' | 'text'
  | 'sound' | 'spell' // lesson 0: a sound and its words; type a word heard spelled out
  | 'pattern' | 'who' | 'person' // forms by person: a "who?" table; who is it about?; change the person

/** Steps answered by typing. */
export const isTyped = (kind: StepKind) => kind === 'type' || kind === 'spell'

/** Steps where the learner sees English and says the Spanish. */
export const isRecall = (kind: StepKind) => kind === 'recall' || kind === 'mix'
/** Say a line that fits: your line in the dialogue, another speaker's (swap), a scene (situation), a frame with one word changed (build), or a known sentence for another person (person). */
export const isLine = (kind: StepKind) =>
  kind === 'turn' || kind === 'swap' || kind === 'situation' || kind === 'build' || kind === 'person'
export type CanDoRating = 'yes' | 'mostly' | 'not_yet'

export interface Summary {
  lesson_id: number
  title: string
  new_items: number
  recalled: number
  first_try: number
  practise_more: string[]
  said_correctly: number
  said_total: number
  understood: number
  heard_total: number
  culture_note: string
  speech_ok: number
  speech_total: number
  turns_ok: number
  turns_total: number
  typed_ok?: number
  typed_total?: number
  read_ok?: number
  read_total?: number
  undos?: number
  chat_turns?: number
  well_done?: string
  fix_ok?: number
  fix_total?: number
  situations_ok?: number
  build_ok?: number
  build_total?: number
  who_ok?: number
  who_total?: number
  person_ok?: number
  person_total?: number
  situations_total?: number
  swap_ok?: number
  swap_total?: number
  can_do?: Record<string, CanDoRating> | null
  practice?: boolean // a practice round, not a lesson
  sounds?: boolean // lesson 0, sounds and letters
}
/** The end-of-lesson conversation (chat steps) or a takeaway to say again (fix steps). */
export interface ChatInfo {
  character?: string
  task?: string
  hint_en?: string
  hint_es?: string
  new_word?: string
  turn?: number
  max_turns?: number
  ended?: boolean
  can_redo?: boolean
  said?: string // fix: what the learner said
  well_done?: string // fix: on the first takeaway
}

/** A line of a dialogue or conversation, or a message in the texting exercise. */
export interface ChatLine {
  speaker: string
  es: string
  en: string
  you: boolean
  full?: string // text: the message in full standard spelling
  better?: string // text: your message corrected, if it had a real mistake
  why?: string
  forms?: { short: string; full: string; new: boolean }[] // text: short forms in the message
  voice?: number // text: index into audio for a voice note, else -1
  answered?: boolean // text: a voice note you've replied to (its text can be shown)
}

export interface Step {
  id: number
  session_id: number
  kind: StepKind
  item_id: string
  es: string
  en: string
  notes: string
  audio: string[]
  slow_audio: string | null // listen: the teacher's clip, slowed down
  prompt_audio: boolean
  position: number
  total: number
  phase_title: string
  choices: string[]
  goals: string[]
  examples: string[]
  task: '' | 'count_words' | 'spot' | 'repeat'
  lines: ChatLine[]
  chat: ChatInfo | null
  pieces: WordPiece[] // word: the build-up, weak syllable first, the whole word last
  table: FormRow[] // pattern: the verb's forms by person; audio is an index into audio
  summary: (Summary & { for_today?: string; drill?: string | null }) | null
}

/** A row of a "who?" table: who, and the form with what changes by person marked strong. */
export interface FormRow {
  who: string
  who_es: string
  form: string
  parts: { text: string; strong: boolean }[]
  audio: number | string // lesson steps: index into the step's audio; home page: the clip's URL
}

export interface PatternInfo {
  id: string
  title: string
  notes: string
  rows: FormRow[]
}

export interface SoundScore {
  letters: string // how the sound is written ("ch", "ho"); "" for x's second sound
  sound: string
  accuracy: number
  native: number | null // the teacher's score for the same sound
  weak: boolean
}

/** A syllable of a scored word: sounds[start:end]. */
export interface SyllableScore {
  text: string
  start: number
  end: number
  weak: boolean
}

export interface WordScore {
  word: string
  accuracy: number
  error: string
  sounds?: SoundScore[]
  syllables?: SyllableScore[]
}

export type PronScore = { overall: number; native: number | null; close: boolean | null; words: WordScore[]; tip?: string }

/** Syllable help: one piece of a word's build-up (re, vere, chévere). */
export interface WordPiece {
  es: string
  scored: boolean // false for a lone syllable the scorer can't judge reliably
  audio: string
  slow: string
}

export interface Feedback {
  verdict: 'correct' | 'near_miss' | 'wrong' | 'unclear' | 'alternative' | 'chat'
  heard: string
  expected: string
  note: string
  differing: string[]
  retry: boolean
  revealed: boolean
  rating: string
  pron: PronScore | null
  practice?: boolean // set by the app for "say it again" tries
  heardAnswer?: boolean // set by the app after "Hear it" on a recall step
  canUndo?: boolean // set by the app: a wrong pick that can be taken back
}

export interface LessonNote {
  note: string
  for_tomorrow: string
  report?: {
    summary: string
    sticking: string[]
    struggling: string[]
    suggestions: { change: string; why: string }[]
  }
}

export interface TutorAnswer {
  answer: string
  examples: { es: string; en: string; audio: string }[]
}

export type Gender = 'male' | 'female' | 'unspecified'

export interface LessonInfo {
  id: number
  label?: number // the number shown (lesson 0 is stored as -1)
  extra?: boolean // outside the units (lesson 0): never "next"
  unit: number
  title: string
  goals: string[]
  items: number
  status: 'new' | 'started' | 'done'
  partway: boolean // started and not finished: Continue or Start over
}

export interface UnitInfo {
  id: number
  title: string
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  if (!r.ok) {
    let detail = r.statusText
    try {
      detail = (await r.json()).detail ?? detail
    } catch {
      /* not JSON */
    }
    throw new Error(detail)
  }
  return r.json() as Promise<T>
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  lessons: () => call<LessonInfo[]>('/api/lessons'),
  units: () => call<UnitInfo[]>('/api/units'),
  patterns: () => call<PatternInfo[]>('/api/patterns'),
  practiceRound: () => call<{ step: Step }>('/api/practice', { method: 'POST' }),
  settings: () => call<{ name: string; gender: Gender | '' }>('/api/settings'),
  setGender: (gender: Gender) => call<{ gender: Gender }>('/api/settings/gender', json({ gender })),
  setName: (name: string) => call<{ name: string }>('/api/settings/name', json({ name })),
  start: (lessonId: number, fresh = false) =>
    call<{ step: Step }>('/api/sessions', json({ lesson_id: lessonId, fresh })),
  current: (sid: number) => call<{ step: Step }>(`/api/sessions/${sid}`),
  open: () => call<{ step: (Step & { lesson_id: number; lesson_title: string; practice?: boolean }) | null }>('/api/sessions/open'),
  next: (step: Step) => call<{ step: Step }>(`/api/sessions/${step.session_id}/next`, json({ step_id: step.id })),
  cando: (step: Step, ratings: CanDoRating[]) =>
    call<{ step: Step }>(`/api/sessions/${step.session_id}/cando`, json({ step_id: step.id, ratings })),
  skip: (step: Step) => call<{ step: Step }>(`/api/sessions/${step.session_id}/skip`, json({ step_id: step.id })),
  hearAnswer: (step: Step) =>
    call<{ ok: boolean }>(`/api/sessions/${step.session_id}/hear-answer`, json({ step_id: step.id })),
  choose: (step: Step, choice: number, latencyMs: number | null) =>
    call<{ feedback: Feedback; step: Step; can_undo: boolean }>(
      `/api/sessions/${step.session_id}/choose`,
      json({ step_id: step.id, choice, latency_ms: latencyMs === null ? null : Math.round(latencyMs) }),
    ),
  undo: (next: Step) => call<{ step: Step }>(`/api/sessions/${next.session_id}/undo`, json({ step_id: next.id })),
  type: (step: Step, text: string, latencyMs: number | null) =>
    call<{ feedback: Feedback; step: Step }>(
      `/api/sessions/${step.session_id}/type`,
      json({ step_id: step.id, text, latency_ms: latencyMs === null ? null : Math.round(latencyMs) }),
    ),
  askAnywhere: (question: string) => call<TutorAnswer>('/api/ask', json({ question })),
  ask: (step: Step, question: string, feedback: Feedback | null, why = false) =>
    call<TutorAnswer>(
      `/api/sessions/${step.session_id}/ask`,
      json({
        question,
        why,
        card: { kind: step.kind, item_id: step.item_id, es: step.es, en: step.en },
        feedback: feedback
          ? {
              heard: feedback.heard,
              expected: feedback.expected,
              verdict: feedback.verdict,
              note: feedback.note,
              weak: (feedback.pron?.words ?? []).flatMap((w) =>
                (w.sounds ?? []).filter((x) => x.weak).map((x) => `“${x.letters}” in ${w.word}`),
              ),
            }
          : null,
      }),
    ),
  chat: (step: Step, audio: Blob) => {
    const form = new FormData()
    form.append('step_id', String(step.id))
    form.append('audio', audio, 'chat.webm')
    return call<{ feedback: Feedback; step: Step }>(`/api/sessions/${step.session_id}/chat`, {
      method: 'POST',
      body: form,
    })
  },
  note: (sid: number) => call<LessonNote>(`/api/sessions/${sid}/note`),
  text: (step: Step, text: string) =>
    call<{ step: Step }>(`/api/sessions/${step.session_id}/text`, json({ step_id: step.id, text })),
  chatRedo: (step: Step) =>
    call<{ step: Step }>(`/api/sessions/${step.session_id}/chat/redo`, json({ step_id: step.id })),
  chatSlow: (step: Step) =>
    call<{ audio: string }>(`/api/sessions/${step.session_id}/chat/slow`, json({ step_id: step.id })),
  wordPieces: (sid: number, word: string, weak: number) =>
    call<{ word: string; pieces: WordPiece[] }>(`/api/sessions/${sid}/word`, json({ word, weak })),
  wordScore: (sid: number, piece: string, word: string, audio: Blob) => {
    const form = new FormData()
    form.append('piece', piece)
    form.append('word', word)
    form.append('audio', audio, 'word.webm')
    return call<{ pron: PronScore | null }>(`/api/sessions/${sid}/word/score`, { method: 'POST', body: form })
  },
  practice: (step: Step, audio: Blob) => {
    const form = new FormData()
    form.append('item_id', step.item_id)
    form.append('audio', audio, 'practice.webm')
    return call<{ feedback: Feedback }>(`/api/sessions/${step.session_id}/practice`, { method: 'POST', body: form })
  },
  answer: (step: Step, audio: Blob, latencyMs: number | null) => {
    const form = new FormData()
    form.append('step_id', String(step.id))
    if (latencyMs !== null) form.append('latency_ms', String(Math.round(latencyMs)))
    form.append('audio', audio, 'answer.webm')
    return call<{ feedback: Feedback; step: Step }>(`/api/sessions/${step.session_id}/answer`, {
      method: 'POST',
      body: form,
    })
  },
}
