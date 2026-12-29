<!-- A photo that is chosen by a click, or a folder that opens and can be chosen whole. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import MediaPicture from '../media/MediaPicture.svelte';
  import { formatBytes } from '#lib/format.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let {
    entry,
    chosen,
    covered,
    looked,
    onpick,
    onopen,
  }: {
    entry: MediaEntry;
    chosen: boolean;
    /** It comes with a folder that is chosen. */
    covered: boolean;
    /** The options are shown for it. */
    looked: boolean;
    onpick: () => void;
    onopen: () => void;
  } = $props();
</script>

<div
  class="relative overflow-hidden rounded-card border {looked
    ? 'border-accent'
    : chosen || covered
      ? 'border-accent-line'
      : 'border-line'} {chosen || covered ? 'bg-accent-soft' : 'bg-surface-1'}"
>
  <button
    type="button"
    class="block w-full cursor-pointer p-1.5 text-left hover:bg-surface-2"
    aria-pressed={entry.is_dir ? undefined : chosen || covered}
    aria-label={entry.is_dir ? `Open folder ${entry.name}` : entry.name}
    title={entry.name}
    onclick={entry.is_dir ? onopen : onpick}
  >
    <MediaPicture {entry} photo />
    <span class="mt-1 block truncate px-0.5 text-meta">{entry.name}</span>
    <span class="block truncate px-0.5 text-caption text-fg-3">
      {entry.is_dir ? 'Folder' : formatBytes(entry.size_bytes)}
    </span>
  </button>
  {#if entry.is_dir}
    <label class="absolute top-0 right-0 flex size-11 cursor-pointer items-center justify-center">
      <input
        type="checkbox"
        class="size-5"
        aria-label="Choose folder {entry.name}"
        checked={chosen || covered}
        disabled={covered && !chosen}
        onchange={onpick}
      />
    </label>
  {:else if chosen || covered}
    <span
      class="pointer-events-none absolute top-3 right-3 rounded-full bg-accent-fill p-1 text-white"
    >
      <Icon name="check" size={14} />
    </span>
  {/if}
</div>
