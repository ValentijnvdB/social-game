<script>
  import { app, act, selectSession } from './lib/state.svelte.js'
  import { api } from './lib/api.js'

  let name = $state('')

  async function create(event) {
    event.preventDefault()
    if (!name.trim()) return
    const session = await act(() => api.createSession(name))
    if (session) {
      name = ''
      selectSession(session.id)
      location.hash = '#/deelnemers'
    }
  }

  function open(id) {
    selectSession(id)
    location.hash = '#/deelnemers'
  }

  function date(us) {
    return new Date(us / 1000).toLocaleDateString('nl-NL', { weekday: 'long', day: 'numeric', month: 'long' })
  }
</script>

<main>
  <h1>Sessies</h1>
  <p class="muted lead">Kies een sessie om deelnemers en clickers te beheren, of maak een nieuwe aan.</p>

  <form class="new" onsubmit={create}>
    <label class="sr-only" for="session-name">Naam van de sessie</label>
    <input id="session-name" class="field" placeholder="Naam van de nieuwe sessie" bind:value={name} />
    <button class="primary" type="submit" disabled={!name.trim()}>Sessie maken</button>
  </form>

  <ul class="list">
    {#each app.sessions as s (s.id)}
      <li class:current={s.id === app.sessionId}>
        <button class="row" onclick={() => open(s.id)}>
          <span class="title">{s.name}</span>
          <span class="muted">{date(s.created_us)} · {s.active} actief{s.stopped ? `, ${s.stopped} gestopt` : ''}</span>
          {#if s.id === app.sessionId}<span class="tag">huidige sessie</span>{/if}
        </button>
      </li>
    {:else}
      <li class="empty muted">Nog geen sessies.</li>
    {/each}
  </ul>
</main>

<style>
  main { max-width: 720px; }
  .lead { margin: 6px 0 18px; }
  .new { display: flex; gap: 10px; margin-bottom: 20px; }
  .new input { flex-grow: 1; }
  .list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
  li { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; }
  li.current { border-color: var(--accent-line); background: var(--accent-soft); }
  .row {
    width: 100%; height: auto; min-height: 56px; border: 0; background: transparent; text-align: left;
    display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 10px 16px;
  }
  .title { font-weight: 600; font-size: 15px; }
  .row .tag { margin-left: auto; }
  .empty { padding: 16px; }
</style>
