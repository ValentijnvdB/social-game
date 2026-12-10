<script>
  // A text cell that saves when you leave it. A refresh from the server never overwrites
  // what is being typed.
  let { value = '', label, placeholder = '', onsave, strong = false } = $props()

  let text = $state('')
  let focused = $state(false)

  $effect(() => { if (!focused) text = value })

  function commit() {
    focused = false
    const trimmed = text.trim()
    if (trimmed !== value) onsave(trimmed)
    else text = value
  }
</script>

<input
  aria-label={label}
  {placeholder}
  class:strong
  bind:value={text}
  onfocus={() => (focused = true)}
  onblur={commit}
  onkeydown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { text = value; e.currentTarget.blur() } }}
/>

<style>
  input { border: 0; padding: 0 10px; min-width: 0; width: 100%; height: 100%; min-height: 40px; background: transparent; font-size: 13px; }
  input.strong { font-weight: 500; }
  input:focus { background: var(--accent-soft); }
</style>

