<script>
  import { app, act, clickerLabel } from './lib/state.svelte.js'
  import { api } from './lib/api.js'
  import ButtonMapEditor from './ButtonMapEditor.svelte'

  let openMac = $state(null)

  const setNumber = (c, text) => {
    const n = text === '' ? null : Number(text)
    if (n !== null && (!Number.isInteger(n) || n < 1)) return
    if (n !== c.number) act(() => api.setNumber(c.mac, n))
  }
  const toggleDefective = (c) => act(() => api.setDefective(c.mac, !c.defective))
</script>

<section class="panel" aria-label="Clickers">
  <h2>Clickers</h2>
  <p class="muted hint">Clickers verschijnen hier zodra ze zijn aangezet en de bridge draait. Vul het nummer van de sticker in.</p>
  <ul>
    {#each app.clickers as c (c.mac)}
      <li class:defective={c.defective}>
        <input
          class="num" inputmode="numeric" placeholder="nr" aria-label={'Stickernummer van ' + c.mac}
          value={c.number ?? ''} onchange={(e) => setNumber(c, e.currentTarget.value.trim())}
        />
        <span class="info">
          <span class="mac" title={c.mac}>{c.mac.slice(-8)}</span>
          <span class="muted">{c.participant_name ? c.participant_name : c.defective ? 'defect' : 'vrij'}</span>
        </span>
        <button class="link" onclick={() => (openMac = openMac === c.mac ? null : c.mac)} aria-expanded={openMac === c.mac}
          title="Stel in welk cijfer elke knop telt">
          knoppen{c.button_map ? ' ✱' : ''}
        </button>
        <button class="link" onclick={() => toggleDefective(c)} title="Markeer als defect of weer goed">
          {c.defective ? 'weer goed' : 'defect'}
        </button>
      </li>
      {#if openMac === c.mac}
        <li class="editor-row"><ButtonMapEditor clicker={c} /></li>
      {/if}
    {:else}
      <li class="muted">Nog geen clickers gezien.</li>
    {/each}
  </ul>
</section>

<style>
  .hint { margin: 2px 0 8px; font-size: 12px; }
  ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
  li { display: flex; align-items: center; gap: 8px; font-size: 13px; }
  li.defective { opacity: 0.6; }
  li.editor-row { display: block; border-top: 1px dashed var(--line); margin-top: -2px; }
  .num { width: 46px; height: 32px; border: 1px solid var(--line-strong); border-radius: 6px; padding: 0 6px; text-align: center; }
  .info { display: flex; flex-direction: column; flex-grow: 1; min-width: 0; line-height: 1.2; }
  .mac { font-weight: 600; font-variant-numeric: tabular-nums; }
  button.link { height: 28px; font-size: 12px; }
</style>
