<script>
  import { app, clickerLabel } from './lib/state.svelte.js'

  const byMac = $derived(Object.fromEntries(app.clickers.map((c) => [c.mac, c])))
  const who = (e) => e.participant_name ?? 'niet gekoppeld'
  const ago = (s) => (s < 1.5 ? 'nu' : s < 60 ? `${Math.round(s)} s geleden` : `${Math.round(s / 60)} min geleden`)
</script>

<section class="panel" aria-label="Laatste drukken">
  <h2>Laatste drukken</h2>
  <p class="muted hint">Handig om een clicker te testen.</p>
  <ul>
    {#each app.recent.filter((e) => e.ev === 'down') as e (e.mac + ':' + e.boot + ':' + e.seq + e.ev)}
      <li class:unpaired={!e.participant_name}>
        <span class="btn" title={e.btn !== e.raw_btn ? `Fysieke knop ${e.raw_btn}` : undefined}>{e.btn}</span>
        <span class="who">{who(e)} <span class="muted">· {byMac[e.mac] ? clickerLabel(byMac[e.mac]) : e.mac.slice(-8)}</span></span>
        <span class="muted when">{ago(e.seconds_ago)}</span>
      </li>
    {:else}
      <li class="muted">Nog geen drukken ontvangen.</li>
    {/each}
  </ul>
</section>

<style>
  .hint { margin: 2px 0 8px; font-size: 12px; }
  ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
  li { display: flex; align-items: center; gap: 8px; font-size: 13px; }
  .btn {
    width: 26px; height: 26px; border-radius: 6px; background: var(--accent-soft); color: var(--accent);
    display: inline-flex; align-items: center; justify-content: center; font-weight: 700; flex-shrink: 0;
  }
  li.unpaired .btn { background: #f0f2f5; color: var(--muted); }
  .who { flex-grow: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .when { font-size: 11px; white-space: nowrap; }
</style>
