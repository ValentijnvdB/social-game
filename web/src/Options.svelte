<script>
  // The answers of a multiple choice question, each with the number to press.
  let { options, highlight = null } = $props()
</script>

{#if options?.length}
  <ol class="options">
    {#each options as text, i}
      <li class:right={highlight === i + 1}><b>{i + 1}</b><span>{text}</span></li>
    {/each}
  </ol>
{/if}

<style>
  .options { list-style: none; padding: 0; margin: 0; display: grid; gap: 0.5em; }
  .options li { display: flex; align-items: center; gap: 0.8em; padding: 0.4em 0.8em; border: 2px solid var(--line); border-radius: 12px; background: var(--surface); }
  .options b { font-family: var(--font-display); min-width: 1.4em; height: 1.4em; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; background: var(--accent-soft); color: var(--accent); }
  .options li.right { border-color: var(--ok); background: var(--ok-soft); }
  .options li.right b { background: var(--ok); color: #fff; }
</style>
