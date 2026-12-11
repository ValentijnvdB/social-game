// Quizzes in the editor: empty drafts, checks, and export/import as a JSON file.
import { api, imageUrl } from './api.js'

export const MIN_OPTIONS = 2
export const MAX_OPTIONS = 6 // a clicker has six buttons

let nextKey = 1
const key = () => nextKey++

export const blankQuestion = () => ({ key: key(), text: '', options: ['', ''], answer: 1, seconds: null, image: null })

export const blankQuiz = () => ({ id: null, title: '', default_seconds: null, questions: [blankQuestion()] })

/** A quiz from the server (or a file) as an editable draft: every question gets a key for the list. */
export function toDraft(quiz) {
  return {
    id: quiz.id ?? null,
    title: quiz.title ?? '',
    default_seconds: quiz.default_seconds ?? null,
    questions: (quiz.questions ?? []).map((q) => ({
      key: key(),
      text: q.text ?? '',
      options: [...(q.options ?? ['', ''])],
      answer: Number(q.answer) || 1,
      seconds: q.seconds ?? null,
      image: q.image ?? null,
    })),
  }
}

// An empty number field binds to null or ''.
const seconds = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Number(v))

/** What the server stores. */
export function toPayload(draft) {
  return {
    title: draft.title.trim(),
    default_seconds: seconds(draft.default_seconds),
    questions: draft.questions.map((q) => ({
      text: q.text.trim(),
      options: q.options.map((o) => o.trim()),
      answer: q.answer,
      seconds: seconds(q.seconds),
      image: q.image,
    })),
  }
}

/** What is wrong with one question (from toPayload), without its number. */
function questionProblems(q) {
  const out = []
  if (!q.text) out.push('vul de vraag in.')
  if (q.options.length < MIN_OPTIONS || q.options.length > MAX_OPTIONS) out.push(`geef ${MIN_OPTIONS} tot ${MAX_OPTIONS} antwoorden.`)
  if (q.options.some((o) => !o)) out.push('een antwoord is leeg.')
  if (!(q.answer >= 1 && q.answer <= q.options.length)) out.push('kies het goede antwoord.')
  if (q.seconds != null && q.seconds < 0) out.push('de tijd kan niet negatief zijn.')
  return out
}

/** What is wrong with a draft, in words for the leader. Empty when it can be saved.
 *  `questions` holds the keys of the questions that have something wrong. */
export function problems(draft) {
  const out = []
  const questions = []
  const p = toPayload(draft)
  if (!p.title) out.push('Geef de quiz een titel.')
  if (p.default_seconds != null && p.default_seconds < 0) out.push('De standaardtijd kan niet negatief zijn.')
  if (!p.questions.length) out.push('Voeg minstens één vraag toe.')
  p.questions.forEach((q, i) => {
    const wrong = questionProblems(q)
    if (wrong.length) questions.push(draft.questions[i].key)
    for (const w of wrong) out.push(`Vraag ${i + 1}: ${w}`)
  })
  return { messages: out, questions }
}

const asDataUrl = (blob) => new Promise((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => resolve(reader.result)
  reader.onerror = () => reject(reader.error)
  reader.readAsDataURL(blob)
})

/** Download a saved quiz as a JSON file. Pictures go inside the file, so it works on another server. */
export async function exportQuiz(id) {
  const quiz = await api.quiz(id)
  const questions = []
  for (const q of quiz.questions) {
    let image = null
    if (q.image) {
      const response = await fetch(imageUrl(q.image))
      if (response.ok) image = await asDataUrl(await response.blob())
    }
    questions.push({ text: q.text, options: q.options, answer: q.answer, seconds: q.seconds, image })
  }
  const file = { title: quiz.title, default_seconds: quiz.default_seconds, questions }
  const url = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = `${quiz.title.replace(/[\\/:*?"<>|]+/g, '_') || 'quiz'}.json`
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Read a quiz file as a new draft (not saved yet). Pictures in the file are uploaded. */
export async function importQuiz(file) {
  let data
  try {
    data = JSON.parse(await file.text())
  } catch {
    throw new Error('Dit bestand is geen quiz (geen geldige JSON).')
  }
  if (!data || !Array.isArray(data.questions)) throw new Error('Dit bestand is geen quiz: er staan geen vragen in.')
  const questions = []
  for (const q of data.questions) {
    let image = null
    if (typeof q.image === 'string' && q.image.startsWith('data:')) {
      const blob = await (await fetch(q.image)).blob()
      image = (await api.uploadImage(blob)).id
    }
    questions.push({ ...q, image })
  }
  return toDraft({ title: data.title ?? file.name.replace(/\.json$/i, ''), default_seconds: data.default_seconds, questions })
}
