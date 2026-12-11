// Thin wrapper around fetch for the server API.

export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

async function call(method, path, body, raw = null) {
  let response
  try {
    response = await fetch('api' + path, raw ? { method, headers: { 'content-type': raw }, body } : {
      method,
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'Geen verbinding met de server')
  }
  if (!response.ok) {
    let detail = response.statusText
    try {
      const json = await response.json()
      detail = typeof json.detail === 'string' ? json.detail : JSON.stringify(json.detail)
    } catch { /* keep the status text */ }
    throw new ApiError(response.status, dutch(detail))
  }
  return response.status === 204 ? null : response.json()
}

// The server speaks English; these messages are shown to the session leader.
function dutch(message) {
  const table = [
    ['already belongs to another participant', 'Deze clicker is al van een andere deelnemer. Maak hem eerst los.'],
    ['participant has stopped', 'Deze deelnemer is gestopt.'],
    ['marked defective', 'Deze clicker is als defect gemarkeerd.'],
    ['is already used by another clicker', 'Dit nummer is al in gebruik.'],
    ['name is empty', 'Vul een naam in.'],
    ['the map needs', 'De knoppen moeten zes cijfers van 1 tot 6 zijn.'],
    ['a game is already playing', 'Er speelt al een spel in deze sessie.'],
    ['no game is playing', 'Er speelt geen spel.'],
    ['no free pairing code', 'Geen vrije koppelcode. Probeer het zo opnieuw.'],
    ['the picture must be', 'Een plaatje moet PNG, JPEG, GIF of WebP zijn.'],
    ['larger than 5 MB', 'Dit plaatje is groter dan 5 MB.'],
    ['not found: quiz', 'Deze quiz bestaat niet meer.'],
  ]
  for (const [needle, text] of table) if (message.includes(needle)) return text
  return message
}

export const api = {
  status: () => call('GET', '/status'),
  sessions: () => call('GET', '/sessions'),
  session: (id) => call('GET', `/sessions/${id}`),
  createSession: (name) => call('POST', '/sessions', { name }),
  changeSession: (id, change) => call('PATCH', `/sessions/${id}`, change),
  addParticipant: (sessionId, name) => call('POST', `/sessions/${sessionId}/participants`, { name }),
  changeParticipant: (id, change) => call('PATCH', `/participants/${id}`, change),
  startPairing: (id) => call('POST', `/participants/${id}/pairing`),
  cancelPairing: (id) => call('DELETE', `/participants/${id}/pairing`),
  assignClicker: (id, mac) => call('PUT', `/participants/${id}/clicker`, { mac }),
  releaseClicker: (id) => call('DELETE', `/participants/${id}/clicker`),
  clickers: () => call('GET', '/clickers'),
  setNumber: (mac, number) => call('PUT', `/clickers/${encodeURIComponent(mac)}/number`, { number }),
  setButtonMap: (mac, map) => call('PUT', `/clickers/${encodeURIComponent(mac)}/button-map`, { map }),
  setDefective: (mac, defective) => call('PUT', `/clickers/${encodeURIComponent(mac)}/defective`, { defective }),
  games: () => call('GET', '/games'),
  startRun: (sessionId, gameId) => call('POST', `/sessions/${sessionId}/run`, { game_id: gameId }),
  runCommand: (sessionId, body) => call('POST', `/sessions/${sessionId}/run/command`, body),
  quizzes: () => call('GET', '/quizzes'),
  quiz: (id) => call('GET', `/quizzes/${id}`),
  createQuiz: (quiz) => call('POST', '/quizzes', quiz),
  updateQuiz: (id, quiz) => call('PUT', `/quizzes/${id}`, quiz),
  deleteQuiz: (id) => call('DELETE', `/quizzes/${id}`),
  uploadImage: (blob) => call('POST', '/images', blob, blob.type || 'application/octet-stream'),
  recent: (limit = 12) => call('GET', `/events/recent?limit=${limit}`),
}

/** Where the browser loads a picture from. */
export const imageUrl = (id) => `api/images/${encodeURIComponent(id)}`
