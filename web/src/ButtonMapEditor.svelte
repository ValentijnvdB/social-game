<script>
  // Sets, for one clicker, which number each physical button counts as. For a clicker whose
  // buttons are wired differently. The server keeps the raw button and applies this when reading.
  import { app, act } from './lib/state.svelte.js'
  import { api } from './lib/api.js'

  let { clicker } = $props()

  const identity = [1, 2, 3, 4, 5, 6]
  const presets = [
    { label: 'Standaard', map: identity },
    { label: 'Paren wisselen (1↔2, 3↔4, 5↔6)', map: [2, 1, 4, 3, 6, 5] },
    { label: 'Omkeren (1↔6, 2↔5, 3↔4)', map: [6, 5, 4, 3, 2, 1] },
  ]

  const current = $derived(clicker.button_map ?? identity)

  const save = (map) => act(() => api.setButtonMap(clicker.mac, map))
  const change = (index, value) => save(current.map((v, i) => (i === index ? Number(value) : v)))

  // ---- learn by pressing ----
  let learning = $state(false)
  let step = $state(1)               // the number the next press will become
  let draft = $state([])             // draft[rawButton - 1] = number
  let message = $state('')
  let seen = new Set()
  let last = null                    // the press that was accepted last: { raw, mboot, ts }
  const BOUNCE_US = 700_000          // the same button again within this time is the same press

  const key = (e) => `${e.mac}:${e.boot}:${e.seq}`

  function start() {
    seen = new Set(app.recent.map(key))     // ignore everything that was pressed before
    last = null
    draft = [0, 0, 0, 0, 0, 0]
    step = 1
    message = ''
    learning = true
  }

  $effect(() => {
    if (!learning) return
    const fresh = app.recent.filter((e) => e.mac === clicker.mac && e.ev === 'down' && !seen.has(key(e))).reverse()
    for (const e of fresh) {
      seen.add(key(e))
      // A button can report a second press shortly after the first (contact bounce when it is
      // released). That is the same press, not a new one.
      if (last && last.raw === e.raw_btn && last.mboot === e.mboot && e.ts_us - last.ts < BOUNCE_US) continue
      if (draft[e.raw_btn - 1]) {
        message = `Knop die als ${draft[e.raw_btn - 1]} telt is al gebruikt. Druk op een andere knop.`
        continue
      }
      draft[e.raw_btn - 1] = step
      last = { raw: e.raw_btn, mboot: e.mboot, ts: e.ts_us }
      message = ''
      step += 1
      if (step > 6) {
        learning = false
        save([...draft])
        return
      }
    }
  })
</script>

<div class="editor">
  {#if learning}
    <p class="ask" role="status">Druk op de knop die <strong>{step}</strong> moet worden. <span class="muted">({step} van 6)</span></p>
    {#if message}<p class="warn">{message}</p>{/if}
    <button onclick={() => (learning = false)}>Stoppen</button>
  {:else}
    <p class="muted hint">Welk cijfer telt elke fysieke knop? Alleen voor een clicker die anders is aangesloten.</p>
    <div class="selects">
      {#each current as value, i}
        <label>
          <span>knop {i + 1}</span>
          <select {value} aria-label={`Fysieke knop ${i + 1} telt als`} onchange={(e) => change(i, e.currentTarget.value)}>
            {#each identity as n}<option value={n}>{n}</option>{/each}
          </select>
        </label>
      {/each}
    </div>
    <div class="actions">
      <button class="primary" onclick={start}>Leer door te drukken</button>
      {#each presets as preset}
        <button onclick={() => save(preset.map)}>{preset.label}</button>
      {/each}
    </div>
  {/if}
</div>

<style>
  .editor { padding: 10px 0 4px; display: flex; flex-direction: column; gap: 8px; }
  .hint { margin: 0; font-size: 12px; }
  .selects { display: grid; grid-template-columns: repeat(6, 1fr); gap: 4px; }
  label { display: flex; flex-direction: column; font-size: 11px; color: var(--muted); gap: 2px; }
  select { height: 32px; border: 1px solid var(--line-strong); border-radius: 6px; padding: 0 4px; background: var(--surface); }
  .actions { display: flex; flex-direction: column; gap: 6px; }
  .actions button { height: 34px; font-size: 12px; text-align: left; }
  .ask { margin: 0; font-size: 14px; }
  .ask strong { font-family: var(--font-display); font-size: 20px; color: var(--accent); }
  .warn { margin: 0; color: var(--warn); font-size: 12px; }
</style>
