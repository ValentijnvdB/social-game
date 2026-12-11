<script>
  // Make or change a quiz: title, default time, and questions with 2 to 6 answers and a picture.
  import { SvelteSet } from 'svelte/reactivity'
  import { act, app } from './lib/state.svelte.js'
  import { api, imageUrl } from './lib/api.js'
  import { MAX_OPTIONS, MIN_OPTIONS, blankQuestion, problems, toPayload } from './lib/quiz.js'

  let { draft, onclose } = $props()

  // The draft is copied once: the editor owns it from here on.
  // svelte-ignore state_referenced_locally
  let quiz = $state(draft)
  // svelte-ignore state_referenced_locally
  const start = JSON.stringify(toPayload(draft))
  let shownProblems = $state([])
  let saving = $state(false)
  let uploading = $state(null) // key of the question whose picture is uploading
  const collapsed = new SvelteSet() // keys of the questions shown as a single bar
  // svelte-ignore state_referenced_locally
  if (draft.questions.length > 1) for (const q of draft.questions) collapsed.add(q.key) // a saved quiz opens folded

  const toggle = (q) => (collapsed.has(q.key) ? collapsed.delete(q.key) : collapsed.add(q.key))

  const dirty = $derived(JSON.stringify(toPayload(quiz)) !== start)
  const defaultLabel = $derived(
    quiz.default_seconds === '' || quiz.default_seconds == null ? 'geen tijdslimiet' : `${quiz.default_seconds} s`)

  function addQuestion() {
    quiz.questions.push(blankQuestion())
  }

  const foldAll = () => quiz.questions.forEach((q) => collapsed.add(q.key))
  const unfoldAll = () => collapsed.clear()

  function move(i, by) {
    const [q] = quiz.questions.splice(i, 1)
    quiz.questions.splice(i + by, 0, q)
  }

  function removeQuestion(i) {
    const q = quiz.questions[i]
    if ((q.text.trim() || q.options.some((o) => o.trim())) && !confirm(`Vraag ${i + 1} weghalen?`)) return
    quiz.questions.splice(i, 1)
    collapsed.delete(q.key)
  }

  function addOption(q) {
    if (q.options.length < MAX_OPTIONS) q.options.push('')
  }

  function removeOption(q, i) {
    q.options.splice(i, 1)
    if (q.answer === i + 1) q.answer = 1
    else if (q.answer > i + 1) q.answer -= 1
  }

  async function pickImage(q, event) {
    const file = event.currentTarget.files?.[0]
    event.currentTarget.value = ''
    if (!file) return
    uploading = q.key
    const result = await act(() => api.uploadImage(file))
    uploading = null
    if (result) q.image = result.id
  }

  async function save() {
    const found = problems(quiz)
    shownProblems = found.messages
    for (const key of found.questions) collapsed.delete(key) // show what needs fixing
    if (shownProblems.length) return
    saving = true
    const body = toPayload(quiz)
    const saved = await act(() => (quiz.id ? api.updateQuiz(quiz.id, body) : api.createQuiz(body)))
    saving = false
    if (saved) onclose(saved)
  }

  function cancel() {
    if (dirty && !confirm('Je wijzigingen zijn nog niet opgeslagen. Toch stoppen?')) return
    onclose(null)
  }
</script>

<div class="editor">
  <div class="head">
    <h2>{quiz.id ? 'Quiz bewerken' : 'Nieuwe quiz'}</h2>
    <span class="grow"></span>
    <button onclick={cancel}>Annuleren</button>
    <button class="primary" onclick={save} disabled={saving}>{saving ? 'Opslaan…' : 'Opslaan'}</button>
  </div>

  <div class="panel settings">
    <label class="wide">
      <span>Titel</span>
      <input class="field" bind:value={quiz.title} placeholder="Bijvoorbeeld: Muziekquiz" />
    </label>
    <label>
      <span>Standaardtijd per vraag (seconden)</span>
      <input class="field" type="number" min="0" step="1" bind:value={quiz.default_seconds} placeholder="geen limiet" />
    </label>
  </div>

  {#if shownProblems.length}
    <div class="problems" role="alert">
      <b>Nog niet klaar om op te slaan:</b>
      <ul>{#each shownProblems as p}<li>{p}</li>{/each}</ul>
    </div>
  {/if}

  {#each quiz.questions as q, i (q.key)}
    <section class="panel question" class:folded={collapsed.has(q.key)} aria-label={`Vraag ${i + 1}`}>
      <div class="qhead">
        <button class="icon fold" class:open={!collapsed.has(q.key)} onclick={() => toggle(q)}
                aria-expanded={!collapsed.has(q.key)}
                aria-label={`Vraag ${i + 1} ${collapsed.has(q.key) ? 'uitklappen' : 'inklappen'}`}>
          <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </button>
        <h3>Vraag {i + 1}</h3>
        {#if collapsed.has(q.key)}
          <button class="summary" onclick={() => toggle(q)} tabindex="-1">
            {q.text.trim() || 'Nog geen vraag ingevuld'}
          </button>
        {:else}
          <span class="grow"></span>
        {/if}
        <button class="icon" onclick={() => move(i, -1)} disabled={i === 0} aria-label={`Vraag ${i + 1} omhoog`} title="Omhoog">↑</button>
        <button class="icon" onclick={() => move(i, 1)} disabled={i === quiz.questions.length - 1} aria-label={`Vraag ${i + 1} omlaag`} title="Omlaag">↓</button>
        <button class="icon trash" onclick={() => removeQuestion(i)} disabled={quiz.questions.length === 1}
                aria-label={`Vraag ${i + 1} weghalen`} title="Vraag weghalen">
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M2.5 4h11M6 4V2.5h4V4M4 4l.7 9.5h6.6L12 4M6.8 6.5v4.5M9.2 6.5v4.5"/>
          </svg>
        </button>
      </div>

      {#if !collapsed.has(q.key)}

      <label class="wide">
        <span class="sr-only">Tekst van vraag {i + 1}</span>
        <textarea class="field" rows="2" bind:value={q.text} placeholder="Typ de vraag"></textarea>
      </label>

      <fieldset>
        <legend>Antwoorden <span class="muted">(kies het goede antwoord)</span></legend>
        {#each q.options as _, j}
          <div class="option" class:right={q.answer === j + 1}>
            <input type="radio" name={`answer-${q.key}`} value={j + 1} bind:group={q.answer}
                   aria-label={`Antwoord ${j + 1} is goed`} />
            <b>{j + 1}</b>
            <input class="field" bind:value={q.options[j]} placeholder={`Antwoord ${j + 1}`}
                   aria-label={`Antwoord ${j + 1} van vraag ${i + 1}`} />
            <button class="small" onclick={() => removeOption(q, j)} disabled={q.options.length <= MIN_OPTIONS}
                    aria-label={`Antwoord ${j + 1} weghalen`}>×</button>
          </div>
        {/each}
        {#if q.options.length < MAX_OPTIONS}
          <button class="link" onclick={() => addOption(q)}>+ Antwoord toevoegen</button>
        {/if}
      </fieldset>

      <div class="extras">
        <label>
          <span>Tijd (seconden)</span>
          <input class="field" type="number" min="0" step="1" bind:value={q.seconds}
                 placeholder={`standaard: ${defaultLabel}`} />
          <small class="muted">Leeg = standaardtijd, 0 = geen limiet</small>
        </label>
        <div class="image">
          <span>Plaatje</span>
          {#if q.image}
            <img src={imageUrl(q.image)} alt={`Plaatje bij vraag ${i + 1}`} />
            <button class="link" onclick={() => (q.image = null)}>Plaatje weghalen</button>
          {:else}
            <input type="file" accept="image/png,image/jpeg,image/gif,image/webp" disabled={uploading === q.key}
                   onchange={(e) => pickImage(q, e)} aria-label={`Plaatje bij vraag ${i + 1}`} />
            {#if uploading === q.key}<small class="muted">Uploaden…</small>{/if}
          {/if}
        </div>
      </div>
      {/if}
    </section>
  {/each}

  <div class="foot">
    <button onclick={addQuestion}>+ Vraag toevoegen</button>
    {#if quiz.questions.length > 1}
      <button class="link" onclick={foldAll}>Alles inklappen</button>
      <button class="link" onclick={unfoldAll}>Alles uitklappen</button>
    {/if}
    <span class="grow"></span>
    <button onclick={cancel}>Annuleren</button>
    <button class="primary" onclick={save} disabled={saving}>Opslaan</button>
  </div>
  {#if app.error}<p class="muted">{app.error}</p>{/if}
</div>

<style>
  .editor { display: flex; flex-direction: column; gap: 14px; margin-top: 16px; max-width: 860px; }
  .head, .foot, .qhead { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .grow { flex-grow: 1; }
  h3 { margin: 0; font-size: 15px; }
  label { display: flex; flex-direction: column; gap: 4px; }
  label > span, .image > span, legend { font-weight: 600; font-size: 13px; }
  .settings { display: grid; grid-template-columns: 2fr 1fr; gap: 14px; }
  .question { display: flex; flex-direction: column; gap: 12px; }
  textarea.field { height: auto; padding: 8px 10px; resize: vertical; font: inherit; border-radius: var(--radius); border: 1px solid var(--line-strong); }
  fieldset { border: 0; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
  .option { display: flex; gap: 8px; align-items: center; width: 100%; padding: 2px 6px; border-radius: var(--radius); }
  .option.right { background: var(--ok-soft); }
  .option b { min-width: 1.2em; text-align: center; }
  .option .field { flex-grow: 1; }
  .small { height: 32px; padding: 0 10px; }
  .qhead { flex-wrap: nowrap; }
  .question.folded { padding: 8px 12px; }
  .question.folded h3 { font-weight: 400; color: var(--muted); }
  .icon { width: 32px; height: 32px; padding: 0; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; }
  .fold { border: 0; background: transparent; }
  .fold svg { transition: transform 0.15s; }
  .fold.open svg { transform: rotate(90deg); }
  .trash:not(:disabled):hover { color: var(--warn); border-color: var(--warn); }
  .qhead h3 { white-space: nowrap; }
  .summary {
    flex: 1; min-width: 0; height: 32px; border: 0; background: transparent; text-align: left; padding: 0 6px;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600;
  }
  .extras { display: grid; grid-template-columns: 1fr 2fr; gap: 14px; align-items: start; }
  .image { display: flex; flex-direction: column; gap: 6px; align-items: flex-start; }
  .image img { max-width: 240px; max-height: 160px; border-radius: var(--radius); border: 1px solid var(--line); }
  .problems { background: var(--warn-soft); color: var(--warn); border: 1px solid var(--warn); border-radius: var(--radius); padding: 10px 14px; }
  .problems ul { margin: 6px 0 0; padding-left: 20px; }
  @media (max-width: 760px) { .settings, .extras { grid-template-columns: 1fr; } }
</style>
