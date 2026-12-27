<!-- Tells of a search shortly after the last key, or at once with Enter. "/" goes to it, Escape empties it. -->
<script lang="ts">
  import { onDestroy } from 'svelte';
  import Icon from './Icon.svelte';
  import { dialogOpen } from '#lib/dialogs.js';
  import { MAX_QUERY } from '#lib/filters.js';

  let {
    value,
    label,
    onsearch,
  }: { value: string; label: string; onsearch: (text: string) => void } = $props();

  const PAUSE_MS = 250;
  let input: HTMLInputElement;
  let told = '';
  let text = $state('');
  let timer: ReturnType<typeof setTimeout> | undefined;

  // Only a search from outside replaces the text: what is being typed is ahead of the address.
  $effect.pre(() => {
    if (value !== told) text = told = value;
  });

  function tell() {
    clearTimeout(timer);
    if (text.trim() === told) return;
    told = text.trim();
    onsearch(told);
  }

  function oninput() {
    clearTimeout(timer);
    timer = setTimeout(tell, PAUSE_MS);
  }

  function onkeydown(e: KeyboardEvent) {
    if (e.key === 'Enter') tell();
    if (e.key === 'Escape' && text) {
      e.preventDefault();
      text = '';
      tell();
    }
  }

  function focusOnSlash(e: KeyboardEvent) {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || dialogOpen()) return;
    if ((e.target as HTMLElement).closest('input, textarea, select')) return;
    e.preventDefault();
    input.select();
    input.focus();
  }

  onDestroy(() => clearTimeout(timer));
</script>

<svelte:window onkeydown={focusOnSlash} />

<label class="relative min-w-48 flex-1">
  <span class="sr-only">{label}</span>
  <Icon
    name="search"
    class="pointer-events-none absolute top-1/2 left-2 -translate-y-1/2 text-fg-3"
  />
  <input
    bind:this={input}
    bind:value={text}
    type="search"
    class="input pl-8"
    placeholder="{label} (/)"
    maxlength={MAX_QUERY}
    autocomplete="off"
    spellcheck="false"
    {oninput}
    {onkeydown}
  />
</label>
