// Live state of one session over a WebSocket. Reconnects by itself; the page shows the last
// state it has and says when the connection is lost.

export function liveSession(getSessionId) {
  const live = $state({ state: null, connected: false })
  let socket = null
  let timer = null
  let stopped = false
  let current = null

  function connect() {
    const id = getSessionId()
    if (stopped || !id) { timer = setTimeout(connect, 1000); return }
    if (id !== current) { current = id; live.state = null }
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
    const base = location.pathname.replace(/[^/]*$/, '')
    socket = new WebSocket(`${proto}//${location.host}${base}ws/session/${id}`)
    socket.onopen = () => { live.connected = true }
    socket.onmessage = (e) => { live.state = JSON.parse(e.data) }
    socket.onclose = () => {
      live.connected = false
      socket = null
      if (!stopped) timer = setTimeout(connect, 1000)
    }
  }
  connect()

  return {
    live,
    stop() { stopped = true; clearTimeout(timer); socket?.close() },
  }
}
