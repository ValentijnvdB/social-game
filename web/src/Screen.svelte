<script>
  import { onMount } from 'svelte'
  import { imageUrl } from './lib/api.js'
  import { liveSession } from './lib/live.svelte.js'
  import Feedback from './Feedback.svelte'
  import Options from './Options.svelte'
  import Standings from './Standings.svelte'

  let { sessionId } = $props()
  const channel = liveSession(() => sessionId)
  const live = channel.live
  onMount(() => () => channel.stop())

  const state = $derived(live.state)
  const run = $derived(state?.run)
  const page = $derived(run?.page)
</script>

<div class="screen">
  {#if !state}
    <p class="center muted">{live.connected ? 'Laden…' : 'Verbinden met de server…'}</p>
  {:else if !run}
    <div class="center">
      <h1>{state.session.name}</h1>
      <p class="muted">Het spel begint zo.</p>
    </div>
  {:else if page.kind === 'intro'}
    <div class="center">
      <h1>{page.title ?? run.game.name}</h1>
      {#if page.text}<p class="big">{page.text}</p>{/if}
    </div>
  {:else if page.about != null}
    <div class="action">
      <h1>{page.title}</h1>
      {#if page.image}<img class="picture" src={imageUrl(page.image)} alt="" />{/if}
      <Options options={page.options} highlight={page.answer} />
      <p class="big">{page.text}</p>
      <Feedback feedback={run.feedback} />
      <Standings standings={state.standings} limit={5} />
    </div>
  {:else if page.kind === 'result'}
    <div class="center">
      <h1>{page.title}</h1>
      {#if page.text}<p class="big">{page.text}</p>{/if}
      <Standings standings={state.standings} limit={10} />
    </div>
  {:else if page.kind === 'explain' || page.kind === 'info'}
    <div class="center">
      <h1>{page.title}</h1>
      {#if page.text}<p class="big">{page.text}</p>{/if}
    </div>
  {:else if page.kind === 'action'}
    <div class="action">
      <h1>{page.instruction ?? page.title}</h1>
      {#if page.image}<img class="picture" src={imageUrl(page.image)} alt="" />{/if}
      <div class:closed={run.action.ended}><Options options={page.options} /></div>
      {#if run.action.ended}
        <div class="closed-note" role="status">Tijd is om. Antwoorden tellen niet meer mee.</div>
      {:else if run.action.remaining_sec != null}
        <div class="timer">{Math.ceil(run.action.remaining_sec)}</div>
      {/if}
      <Feedback feedback={run.feedback} total={state.counts.with_clicker} />
      <p class="muted">{state.counts.chosen} van {state.counts.with_clicker} hebben gekozen</p>
    </div>
  {/if}

  {#if state?.last_presses?.length}
    <div class="last" aria-live="polite">
      {#each state.last_presses as p (p.participant_id)}
        <span class="chip"><b>{p.participant}</b> {p.digits}</span>
      {/each}
    </div>
  {/if}
  {#if !live.connected && state}<div class="offline">Verbinding verbroken…</div>{/if}
</div>

<style>
  .screen { min-height: 100vh; padding: 5vh 6vw; display: flex; flex-direction: column; gap: 3vh; background: var(--surface); font-size: clamp(16px, 2.2vw, 32px); }
  .center { margin: auto; text-align: center; max-width: 24em; }
  .center h1, .action h1 { font-size: 2.2em; }
  .big { font-size: 1.1em; line-height: 1.5; }
  .action { flex-grow: 1; display: flex; flex-direction: column; gap: 2vh; }
  .picture { max-width: 100%; max-height: 38vh; object-fit: contain; align-self: flex-start; border-radius: 12px; }
  .closed { opacity: 0.55; }
  .closed-note { align-self: flex-start; background: var(--warn-soft); color: var(--warn); border: 2px solid var(--warn); border-radius: 12px; padding: 0.3em 0.9em; font-weight: 700; }
  .timer { font-family: var(--font-display); font-size: 4em; font-weight: 700; }
  .last { display: flex; gap: 12px; flex-wrap: wrap; }
  .chip { background: var(--accent-soft); border: 1px solid var(--accent-line); padding: 6px 16px; border-radius: 999px; }
  .chip b { margin-right: 8px; }
  .offline { position: fixed; right: 16px; bottom: 16px; background: var(--warn-soft); color: var(--warn); padding: 8px 14px; border-radius: 8px; font-size: 14px; }
</style>
