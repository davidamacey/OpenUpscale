<!-- Opened with "?" anywhere outside a text field. -->
<script lang="ts">
  import Modal from './Modal.svelte';
  import { dialogOpen } from '#lib/dialogs.js';
  import { sessionStore } from '#lib/stores/session.svelte.js';

  let open = $state(false);

  const SHORTCUTS = [
    ['Space', 'Viewer: play or pause'],
    ['1 to 6', 'Viewer: show that output'],
    [', and .', 'Viewer: one frame back or forward'],
    ['Left, Right', 'Viewer: one second back or forward'],
    ['L', 'Viewer: loop on or off'],
    ['S', 'Viewer: side by side or one at a time'],
    ['O', 'Viewer: the original instead of the output'],
    ['W', 'Viewer: wipe from the original to the output'],
    ['T', 'Viewer: the original in its own size'],
    ['+, -, 0', 'Viewer: zoom in, zoom out, fit'],
    ['Ctrl and wheel', 'Viewer: zoom at the pointer'],
    ['/', 'Search the list'],
    ['?', 'Show this list'],
    ['Esc', 'Close a dialog, or empty the search'],
  ];

  function onkeydown(e: KeyboardEvent) {
    const target = e.target as HTMLElement;
    if (e.key !== '?' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (target.closest('input, textarea, select, [contenteditable]')) return;
    if (sessionStore.locked || dialogOpen()) return;
    open = true;
  }
</script>

<svelte:window {onkeydown} />

{#if open}
  <Modal title="Keyboard shortcuts" onclose={() => (open = false)}>
    <dl class="space-y-2">
      {#each SHORTCUTS as [key, action] (key)}
        <div class="flex justify-between gap-3">
          <dt><kbd class="chip">{key}</kbd></dt>
          <dd class="text-body text-fg-2">{action}</dd>
        </div>
      {/each}
    </dl>
  </Modal>
{/if}
