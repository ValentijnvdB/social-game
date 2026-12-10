<script>
  // Draws what a game's feedback() returned: bars per number, or a ranking.
  let { feedback, total = 0 } = $props()
  const bars = $derived(Object.entries(feedback?.bars ?? {}))
  const max = $derived(Math.max(1, ...bars.map(([, n]) => n)))
</script>

{#if bars.length}
  <div class="bars">
    {#each bars as [label, n] (label)}
      <div class="bar">
        <div class="count">{n}</div>
        <div class="fill" class:right={label === feedback.highlight} style:height={(n / max) * 100 + '%'}></div>
        <div class="label">{label}</div>
      </div>
    {/each}
  </div>
{:else}
  <p class="muted empty">Nog geen keuzes{total ? ` van ${total} deelnemers` : ''}</p>
{/if}

{#if feedback?.standings?.length}
  <ol class="standings">
    {#each feedback.standings as row}<li><span>{row.name}</span><b>{row.score}</b></li>{/each}
  </ol>
{/if}

<style>
  .bars { display: flex; align-items: flex-end; gap: 18px; height: 220px; padding-top: 24px; }
  .bar { position: relative; flex: 1; max-width: 120px; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; }
  .fill { width: 100%; background: var(--accent); border-radius: 8px 8px 0 0; min-height: 4px; transition: height 0.3s; }
  .fill.right { background: var(--ok); }
  .count { font-weight: 700; font-size: 1.1em; margin-bottom: 4px; }
  .label { margin-top: 6px; font-family: var(--font-display); font-weight: 700; font-size: 1.4em; }
  .empty { padding: 24px 0; }
  .standings { padding: 0; list-style: none; max-width: 420px; }
  .standings li { display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px solid var(--line); }
</style>
