<script>
  import { onMount } from 'svelte'
  import { app, act } from './lib/state.svelte.js'
  import { api } from './lib/api.js'
  import { liveSession } from './lib/live.svelte.js'
  import Feedback from './Feedback.svelte'
  import Options from './Options.svelte'
  import Standings from './Standings.svelte'

  let games = $state([])
  const channel = liveSession(() => app.sessionId)
  const live = channel.live

  onMount(() => {
    api.games().then((g) => { games = g }).catch((e) => { app.error = e.message })
    return () => channel.stop()
  })

  const state = $derived(live.state)
  const run = $derived(state?.run)
  const screenUrl = $derived(app.sessionId ? `${location.origin}${location.pathname}#/scherm/${app.sessionId}` : '')

  const send = (body) => act(() => api.runCommand(app.sessionId, body))
  const start = (gameId) => act(() => api.startRun(app.sessionId, gameId))
  const end = () => { if (confirm('Het spel stoppen?')) send({ cmd: 'end' }) }
  const setHidePresses = (hide) => act(() => api.changeSession(app.sessionId, { hide_presses: hide }))
</script>

<h1>Spel</h1>

{#if !app.sessionId}
  <p class="muted">Kies eerst een sessie op het tabblad Sessie.</p>
{:else}
  <p class="muted">
    Scherm voor de zaal: <a href={screenUrl} target="_blank" rel="noopener">{screenUrl}</a>
    {#if !live.connected}<span class="tag warn">Geen live verbinding</span>{/if}
  </p>
  {#if state}
    <label class="option">
      <input type="checkbox" checked={state.session.hide_presses}
             onchange={(e) => setHidePresses(e.currentTarget.checked)} />
      Verberg wie wat drukt op het scherm zolang een vraag open is
    </label>
  {/if}

  {#if !run}
    <div class="grid">
      {#each games as game (game.id)}
        <div class="panel game">
          <h2>{game.name}</h2>
          <p class="muted">{game.description}</p>
          <p class="meta">{game.duration_min} min · {game.min_players}–{game.max_players} spelers</p>
          <button class="primary" onclick={() => start(game.id)}>Start</button>
        </div>
      {:else}
        <p class="muted">Geen spellen gevonden in de map games/.</p>
      {/each}
    </div>
  {:else}
    <div class="panel now">
      <div class="head">
        <h2>{run.game.name}</h2>
        <span class="muted">Pagina {run.page_index + 1} van {run.page_count}: {run.titles[run.page_index]}</span>
      </div>

      <div class="controls">
        <button onclick={() => send({ cmd: 'prev', page: run.page_index })} disabled={run.page_index === 0}>Vorige</button>
        <button class="primary" onclick={() => send({ cmd: 'next', page: run.page_index })} disabled={run.page_index >= run.page_count - 1}>Volgende</button>
        {#if run.action}
          <button onclick={() => send({ cmd: 'clear', action_id: run.action.id })}>Keuzes wissen</button>
        {/if}
        <span class="grow"></span>
        <button onclick={end}>Stop spel</button>
      </div>

      {#if run.page.kind !== 'action' && run.page.text}<p>{run.page.text}</p>{/if}
      {#if run.page.about != null}<Feedback feedback={run.feedback} />{/if}
      {#if run.page.kind === 'result' || run.page.about != null}<Standings standings={state.standings} />{/if}

      {#if run.page.kind === 'action'}
        <p class="instruction">{run.page.instruction}</p>
        <Options options={run.page.options} />
        {#if run.action.ended}
          <p><span class="tag warn">Tijd is om</span> Nieuwe drukken tellen niet meer mee.</p>
        {:else if run.action.remaining_sec != null}
          <p class="muted">Nog {Math.ceil(run.action.remaining_sec)} s</p>
        {/if}
        <p class="muted">{state.counts.chosen} van {state.counts.with_clicker} deelnemers hebben gekozen
          {#if state.counts.with_clicker < state.counts.active}· {state.counts.active - state.counts.with_clicker} zonder clicker{/if}</p>
        <Feedback feedback={run.feedback} total={state.counts.with_clicker} />
        <ul class="people">
          {#each state.participants as p (p.id)}
            <li class:done={p.choice}><span>{p.name}</span><b>{p.choice?.digits ?? '–'}</b></li>
          {/each}
        </ul>
      {/if}
    </div>
  {/if}
{/if}

<style>
  .option { display: flex; gap: 8px; align-items: center; cursor: pointer; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; margin-top: 16px; }
  .game { display: flex; flex-direction: column; gap: 8px; align-items: flex-start; }
  .game p { margin: 0; }
  .meta { font-size: 13px; color: var(--muted); }
  .now { margin-top: 16px; display: flex; flex-direction: column; gap: 14px; }
  .head { display: flex; gap: 16px; align-items: baseline; flex-wrap: wrap; }
  .controls { display: flex; gap: 8px; flex-wrap: wrap; }
  .grow { flex-grow: 1; }
  .instruction { font-size: 20px; font-weight: 600; margin: 0; }
  .people { list-style: none; padding: 0; margin: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 6px; }
  .people li { display: flex; justify-content: space-between; padding: 8px 10px; border: 1px solid var(--line); border-radius: var(--radius); color: var(--muted); }
  .people li.done { background: var(--ok-soft); color: var(--ink); border-color: var(--ok); }
</style>
