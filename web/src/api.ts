// Types and calls for the Python server (langtutor/server/app.py).

export type StepKind = 'listen' | 'say' | 'recall' | 'done'

export interface Summary {
  lesson_id: number
  title: string
  new_items: number
  recalled: number
  first_try: number
  practise_more: string[]
  said_correctly: number
  said_total: number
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
  prompt_audio: boolean
  position: number
  total: number
  phase_title: string
  summary: Summary | null
}

export interface WordScore {
  word: string
  accuracy: number
  error: string
}

export interface Feedback {
  verdict: 'correct' | 'near_miss' | 'wrong' | 'unclear'
  heard: string
  expected: string
  note: string
  differing: string[]
  retry: boolean
  revealed: boolean
  rating: string
  pron: { overall: number; native: number | null; close: boolean | null; words: WordScore[] } | null
}

export interface LessonInfo {
  id: number
  unit: number
  title: string
  goals: string[]
  items: number
  status: 'new' | 'started' | 'done'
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
  start: (lessonId: number) => call<{ step: Step }>('/api/sessions', json({ lesson_id: lessonId })),
  current: (sid: number) => call<{ step: Step }>(`/api/sessions/${sid}`),
  next: (step: Step) => call<{ step: Step }>(`/api/sessions/${step.session_id}/next`, json({ step_id: step.id })),
  skip: (step: Step) => call<{ step: Step }>(`/api/sessions/${step.session_id}/skip`, json({ step_id: step.id })),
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
