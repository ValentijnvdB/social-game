<script>
  import { app, act, clickerLabel } from './lib/state.svelte.js'
  import { api } from './lib/api.js'
  import CellInput from './CellInput.svelte'
  import ClickerList from './ClickerList.svelte'
  import RecentPresses from './RecentPresses.svelte'

  const session = $derived(app.session)
  const people = $derived(session?.participants ?? [])
  const active = $derived(people.filter((p) => p.status === 'active').length)
  const stopped = $derived(people.length - active)
  const freeClickers = $derived(app.clickers.filter((c) => !c.participant_id && !c.defective))
  const byMac = $derived(Object.fromEntries(app.clickers.map((c) => [c.mac, c])))

  let newName = $state('')
  let newInput = $state()

  async function add() {
    const name = newName.trim()
    if (!name || !session) return
    newName = ''
    await act(() => api.addParticipant(session.id, name))
    newInput?.focus()
  }

  const rename = (p, name) => name ? act(() => api.changeParticipant(p.id, { name })) : null
  const setStatus = (p, status) => act(() => api.changeParticipant(p.id, { status }))
  const startPairing = (p) => act(() => api.startPairing(p.id))
  const cancelPairing = (p) => act(() => api.cancelPairing(p.id))
  const release = (p) => act(() => api.releaseClicker(p.id))
  const assign = (p, mac) => mac ? act(() => api.assignClicker(p.id, mac)) : null
</script>

{#if !session}
  <main class="empty">
    <h1>Deelnemers</h1>
    <p class="muted">Kies eerst een sessie op het tabblad <a href="#/sessie">Sessie</a>.</p>
  </main>
{:else}
  <div class="layout">
    <main>
      <div class="titlebar">
        <div>
          <h1>Deelnemers</h1>
          <div class="muted sub">{session.name} · {active} actief{stopped ? ` · ${stopped} gestopt` : ''}</div>
        </div>
        <div class="grow"></div>
        <button class="primary" onclick={() => newInput?.focus()}>+ Rij</button>
      </div>

      <section class="table" aria-label="Deelnemers van de sessie">
        <div class="grid head" role="row">
          <div>Naam</div><div>Clicker</div><div>Status</div>
        </div>

        {#each people as p (p.id)}
          <div class="grid body" class:stopped={p.status === 'stopped'}>
            <div class="cell name" data-label="Naam">
              <CellInput label="Naam" value={p.name} strong onsave={(v) => rename(p, v)} />
            </div>

            <div class="cell clicker" data-label="Clicker">
              {#if p.open_code}
                <span class="code" aria-label={'Code ' + p.open_code.code.split('').join(' ')}>{p.open_code.code}</span>
                <span class="muted small">nog {Math.ceil(p.open_code.seconds_left)} s</span>
                <span class="grow"></span>
                <button class="icon" title="Koppelen annuleren" aria-label="Koppelen annuleren" onclick={() => cancelPairing(p)}>✕</button>
              {:else if p.clicker_mac}
                <span class="label">{byMac[p.clicker_mac] ? clickerLabel(byMac[p.clicker_mac]) : p.clicker_mac.slice(-8)}</span>
                <span class="grow"></span>
                <button class="icon unlink" title="Loskoppelen" aria-label="Clicker loskoppelen" onclick={() => release(p)}>
                  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M6.5 9.5L4.8 11.2a2 2 0 01-2.8-2.8L3.7 6.7M9.5 6.5l1.7-1.7a2 2 0 012.8 2.8l-1.7 1.7M2 2l2 2M12 12l2 2" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
                </button>
              {:else if p.status === 'active'}
                <select class="pick" aria-label="Clicker kiezen uit lijst" onchange={(e) => { assign(p, e.currentTarget.value); e.currentTarget.value = '' }}>
                  <option value="">uit lijst…</option>
                  {#each freeClickers as c (c.mac)}<option value={c.mac}>{clickerLabel(c)}</option>{/each}
                </select>
                <span class="grow"></span>
                <button class="icon link" title="Koppelen: toon code" aria-label="Clicker koppelen: toon code" onclick={() => startPairing(p)}>
                  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M7 9l2-2M6 5.5l1.5-1.5a2.5 2.5 0 013.5 3.5L9.5 9M10 10.5L8.5 12a2.5 2.5 0 01-3.5-3.5L6.5 7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
                </button>
              {:else}
                <span class="muted">—</span>
              {/if}
            </div>

            <div class="cell" data-label="Status">
              <select aria-label="Status" value={p.status} onchange={(e) => setStatus(p, e.currentTarget.value)}>
                <option value="active">actief</option>
                <option value="stopped">gestopt</option>
              </select>
            </div>
          </div>
        {/each}

        <div class="grid body add">
          <div class="cell name" data-label="Naam">
            <input
              aria-label="Naam van een nieuwe deelnemer"
              placeholder="Nieuwe deelnemer…"
              bind:this={newInput}
              bind:value={newName}
              onkeydown={(e) => e.key === 'Enter' && add()}
              onblur={add}
            />
          </div>
          <div class="cell"></div><div class="cell"></div>
        </div>
      </section>

      <div class="notes muted small">
        <span>Elke naam is direct te bewerken. Enter of weggaan slaat op.</span>
        <span>Koppelen toont 30 seconden een code van 4 cijfers. Laat de deelnemer die intoetsen op de clicker.</span>
      </div>
    </main>

    <aside>
      <RecentPresses />
      <ClickerList />
    </aside>
  </div>
{/if}

<style>
  .layout { display: flex; gap: 20px; align-items: flex-start; }
  main { flex-grow: 1; min-width: 0; display: flex; flex-direction: column; gap: 14px; }
  main.empty { gap: 8px; }
  aside { width: 300px; flex-shrink: 0; display: flex; flex-direction: column; gap: 16px; }
  .titlebar { display: flex; align-items: center; gap: 10px; }
  .sub { margin-top: 4px; font-size: 13px; }
  .grow { flex-grow: 1; }
  .small { font-size: 11px; }

  .table { background: var(--surface); border: 1px solid var(--line-strong); border-radius: 10px; overflow: hidden; font-size: 13px; }
  .grid { display: grid; grid-template-columns: 1.6fr 1.5fr 1fr; }
  .head { background: #f0f2f5; font-size: 12px; font-weight: 600; color: #374151; }
  .head > div { padding: 9px 10px; border-right: 1px solid #dde1e7; }
  .head > div:last-child { border-right: 0; }
  .body { border-top: 1px solid var(--line); min-height: 40px; align-items: stretch; }
  .body.stopped .name :global(input) { color: var(--muted); text-decoration: line-through; }
  .cell { border-right: 1px solid var(--line); display: flex; align-items: center; gap: 6px; min-width: 0; }
  .cell:last-child { border-right: 0; }
  .clicker { padding: 0 6px 0 10px; }
  .cell select { border: 0; background: transparent; height: 100%; min-height: 40px; padding: 0 6px; width: 100%; }
  .cell select.pick { width: auto; color: var(--muted); max-width: 120px; }
  .add input { border: 0; padding: 0 10px; width: 100%; min-height: 40px; background: transparent; font-size: 13px; }
  .add input:focus { background: var(--accent-soft); }

  .code { font-family: var(--font-display); font-weight: 700; font-size: 15px; letter-spacing: 0.12em; color: var(--accent); }
  .label { font-weight: 600; }
  button.icon {
    width: 30px; height: 30px; padding: 0; border-radius: 6px; border: 1px solid var(--line);
    display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;
  }
  button.icon.link { border-color: var(--accent-line); background: var(--accent-soft); color: var(--accent); }
  button.icon.unlink { color: var(--warn); }

  .notes { display: flex; gap: 18px; flex-wrap: wrap; font-size: 12px; }

  @media (max-width: 900px) {
    .layout { flex-direction: column; }
    aside { width: 100%; }
  }
  @media (max-width: 760px) {
    .head { display: none; }
    .grid { grid-template-columns: 1fr 1fr; }
    .cell { border-right: 0; }
    .cell.name { grid-column: 1 / -1; border-bottom: 1px solid var(--line); }
    .cell::before { content: attr(data-label); font-size: 11px; color: var(--muted); padding-left: 10px; }
    .cell.name::before, .clicker::before { display: none; }
  }
</style>
