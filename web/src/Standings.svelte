<script>
  let { standings, limit = null } = $props()
  const shown = $derived(limit ? standings.slice(0, limit) : standings)
</script>

{#if shown.length}
  <ol class="standings">
    {#each shown as row, i (row.participant_id)}
      <li><span class="rank">{i + 1}</span><span class="name">{row.name}</span><b>{row.points}</b></li>
    {/each}
  </ol>
{/if}

<style>
  .standings { list-style: none; padding: 0; margin: 0; max-width: 28em; width: 100%; }
  .standings li { display: flex; gap: 0.8em; padding: 0.3em 0; border-bottom: 1px solid var(--line); }
  .rank { width: 1.6em; color: var(--muted); }
  .name { flex-grow: 1; }
</style>
