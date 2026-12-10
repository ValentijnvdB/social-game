// Shared page state. The server is polled once per second; there is no push channel yet.
import { api } from './api.js'

function stored(key) {
  try { return localStorage.getItem(key) } catch { return null }
}

export const app = $state({
  sessionId: stored('sessionId'),
  sessions: [],
  session: null,
  clickers: [],
  recent: [],
  status: { bridges: 0 },
  error: null,
})

export function selectSession(id) {
  app.sessionId = id
  app.session = null
  try { localStorage.setItem('sessionId', id ?? '') } catch { /* private mode */ }
  refresh()
}

let busy = false
export async function refresh() {
  if (busy) return
  busy = true
  try {
    const [status, sessions, clickers, recent] = await Promise.all([
      api.status(), api.sessions(), api.clickers(), api.recent(),
    ])
    app.status = status
    app.sessions = sessions
    app.clickers = clickers
    app.recent = recent
    if (app.sessionId && !sessions.some((s) => s.id === app.sessionId)) app.sessionId = null
    app.session = app.sessionId ? await api.session(app.sessionId) : null
    app.error = null
  } catch (e) {
    app.error = e.message
  } finally {
    busy = false
  }
}

/** Run an action, show its error (if any) and refresh at once. */
export async function act(fn) {
  try {
    const result = await fn()
    app.error = null
    return result
  } catch (e) {
    app.error = e.message
  } finally {
    refresh()
  }
}

export function startPolling() {
  refresh()
  const timer = setInterval(() => { if (!document.hidden) refresh() }, 1000)
  return () => clearInterval(timer)
}

/** How a clicker is shown: its sticker number, or the end of its address. */
export function clickerLabel(c) {
  if (c.number != null) return `#${c.number}`
  return c.mac.slice(-8)
}
