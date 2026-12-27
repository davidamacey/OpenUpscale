<!-- One video or folder in the grid. -->
<script lang="ts">
  import MediaPicture from './MediaPicture.svelte';
  import { cardLine } from '#lib/gallery.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let { entry, selected, onpick }: { entry: MediaEntry; selected: boolean; onpick: () => void } =
    $props();
</script>

<button
  type="button"
  class="flex w-full cursor-pointer flex-col gap-1 rounded-card border p-2 text-left hover:bg-surface-2 {selected
    ? 'border-accent-line bg-accent-soft'
    : 'border-line bg-surface-1'}"
  aria-current={selected ? 'true' : undefined}
  title={entry.name}
  onclick={onpick}
>
  <MediaPicture {entry} />
  <span class="w-full truncate text-body">{entry.title ?? entry.name}</span>
  <span class="w-full truncate text-meta text-fg-3" title={cardLine(entry)}>{cardLine(entry)}</span>
</button>
