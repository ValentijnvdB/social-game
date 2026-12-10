<script>
  import { onMount } from 'svelte'
  import { app, startPolling } from './lib/state.svelte.js'
  import Sessions from './Sessions.svelte'
  import Participants from './Participants.svelte'
  import Play from './Play.svelte'
  import Screen from './Screen.svelte'

  const tabs = [
    { id: 'sessie', label: 'Sessie' },
    { id: 'deelnemers', label: 'Deelnemers' },
    { id: 'spel', label: 'Spel' },
  ]

  let route = $state(location.hash.slice(2) || 'sessie')
  const onHash = () => { route = location.hash.slice(2) || 'sessie' }

  onMount(() => {
    window.addEventListener('hashchange', onHash)
    const stop = startPolling()
    return () => { window.removeEventListener('hashchange', onHash); stop() }
  })

  const sessionName = $derived(app.session?.name)
</script>

{#if route.startsWith('scherm')}
  <Screen sessionId={route.split('/')[1] || app.sessionId} />
{:else}
<div class="shell">
  <header>
    <div class="brand">Spelavond</div>
    <nav aria-label="Hoofdmenu">
      {#each tabs as tab}
        <a href={'#/' + tab.id} class:active={route === tab.id} aria-current={route === tab.id ? 'page' : undefined}>{tab.label}</a>
      {/each}
    </nav>
    <div class="grow"></div>
    <div class="status" class:bad={app.status.bridges === 0} title="Verbinding tussen de ontvanger (USB) en de server">
      <span class="dot"></span>
      {app.status.bridges > 0 ? 'Bridge verbonden' : 'Geen bridge verbonden'}
    </div>
    {#if sessionName}<div class="session muted">{sessionName}</div>{/if}
  </header>

  {#if app.error}
    <div class="banner" role="alert">{app.error}</div>
  {/if}

  <div class="content">
    {#if route === 'deelnemers'}
      <Participants />
    {:else if route === 'spel'}
      <Play />
    {:else}
      <Sessions />
    {/if}
  </div>

  <nav class="bottom" aria-label="Hoofdmenu (mobiel)">
    {#each tabs as tab}
      <a href={'#/' + tab.id} class:active={route === tab.id}>{tab.label}</a>
    {/each}
  </nav>
</div>
{/if}

<style>
  .shell { min-height: 100vh; display: flex; flex-direction: column; }
  header {
    min-height: 64px; padding: 0 28px; background: var(--surface); border-bottom: 1px solid var(--line);
    display: flex; align-items: center; gap: 28px; flex-wrap: wrap;
  }
  .brand { font-family: var(--font-display); font-weight: 700; font-size: 20px; }
  nav { display: flex; gap: 6px; font-weight: 500; }
  nav a { padding: 8px 12px; border-radius: var(--radius); color: var(--muted); text-decoration: none; }
  nav a.active { background: var(--accent-soft); color: var(--accent); }
  .grow { flex-grow: 1; }
  .status { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--ok); }
  .status .dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
  .status.bad { color: var(--warn); }
  .session { font-size: 13px; }
  .banner { background: #fdecea; color: #7f1d1d; padding: 10px 28px; border-bottom: 1px solid #f5c2c0; }
  .content { flex-grow: 1; padding: 24px 28px; }
  .bottom { display: none; }

  @media (max-width: 760px) {
    header { padding: 10px 16px; gap: 12px; }
    header nav { display: none; }
    .content { padding: 16px; padding-bottom: 88px; }
    .bottom {
      display: flex; position: fixed; left: 0; right: 0; bottom: 0; background: var(--surface);
      border-top: 1px solid var(--line); justify-content: space-around; padding: 6px;
    }
    .bottom a { flex: 1; text-align: center; padding: 12px 8px; }
  }
</style>
