<script>
  import { onMount } from 'svelte'
  import { app, act } from './lib/state.svelte.js'
  import { api, imageUrl } from './lib/api.js'
  import { liveSession } from './lib/live.svelte.js'
  import { blankQuiz, exportQuiz, importQuiz, toDraft } from './lib/quiz.js'
  import Feedback from './Feedback.svelte'
  import Options from './Options.svelte'
  import QuizEditor from './QuizEditor.svelte'
  import Standings from './Standings.svelte'

  let games = $state([])
  let editing = $state(null) // the draft of the quiz in the editor
  const channel = liveSession(() => app.sessionId)
  const live = channel.live

  const loadGames = () => api.games().then((g) => { games = g }).catch((e) => { app.error = e.message })

  onMount(() => {
    loadGames()
    return () => channel.stop()
  })

  const quizGames = $derived(games.filter((g) => g.quiz_id))
  const otherGames = $derived(games.filter((g) => !g.quiz_id))

  async function edit(quizId) {
    const quiz = await act(() => api.quiz(quizId))
    if (quiz) editing = toDraft(quiz)
  }

  async function copy(game) {
    const quiz = await act(() => api.quiz(game.quiz_id))
    if (!quiz) return
    const { title, default_seconds, questions } = quiz
    if (await act(() => api.createQuiz({ title: `${title} (kopie)`, default_seconds, questions }))) loadGames()
  }

  async function remove(game) {
    if (!confirm(`De quiz "${game.name}" verwijderen? Dit kan niet ongedaan worden.`)) return
    await act(() => api.deleteQuiz(game.quiz_id))
    loadGames()
  }

  async function importFile(event) {
    const file = event.currentTarget.files?.[0]
    event.currentTarget.value = ''
    if (!file) return
    const draft = await act(() => importQuiz(file))
    if (draft) editing = draft // opens in the editor; saved when the leader presses Opslaan
  }

  function closeEditor(saved) {
    editing = null
    if (saved) loadGames()
  }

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

  {#if editing}
    <QuizEditor draft={editing} onclose={closeEditor} />
  {:else if !run}
    <div class="grid">
      {#each otherGames as game (game.id)}
        <div class="panel game">
          <h2>{game.name}</h2>
          <p class="muted">{game.description}</p>
          <p class="meta">{game.duration_min} min · {game.min_players}–{game.max_players} spelers</p>
          <button class="primary" onclick={() => start(game.id)}>Start</button>
        </div>
      {/each}
    </div>

    <div class="section-head">
      <h2>Quizzen</h2>
      <span class="grow"></span>
      <label class="import">
        <input type="file" accept="application/json,.json" class="sr-only" onchange={importFile} />
        <span>Quiz importeren</span>
      </label>
      <button class="primary" onclick={() => (editing = blankQuiz())}>Nieuwe quiz</button>
    </div>
    <div class="grid">
      {#each quizGames as game (game.id)}
        <div class="panel game quiz">
          <h2>{game.name}</h2>
          <p class="muted">{game.description}</p>
          <div class="actions">
            <button class="primary" onclick={() => start(game.id)}>Start</button>
            <button onclick={() => edit(game.quiz_id)}>Bewerken</button>
            <button class="link" onclick={() => copy(game)}>Kopiëren</button>
            <button class="link" onclick={() => act(() => exportQuiz(game.quiz_id))}>Exporteren</button>
            <button class="link" onclick={() => remove(game)}>Verwijderen</button>
          </div>
        </div>
      {:else}
        <p class="muted">Nog geen quizzen. Maak er een met "Nieuwe quiz".</p>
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

      {#if run.page.image}<img class="picture" src={imageUrl(run.page.image)} alt="" />{/if}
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
  .section-head { display: flex; gap: 8px; align-items: center; margin-top: 28px; flex-wrap: wrap; }
  .section-head h2 { font-size: 20px; }
  .import span { display: inline-flex; align-items: center; height: 40px; padding: 0 14px; border-radius: var(--radius); border: 1px solid var(--line-strong); background: var(--surface); font-weight: 500; cursor: pointer; }
  .import:focus-within span { outline: 2px solid var(--accent); outline-offset: 1px; }
  .actions { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .picture { max-width: 320px; max-height: 200px; border-radius: var(--radius); object-fit: contain; align-self: flex-start; }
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
