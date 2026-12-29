<!-- The picture of a video or folder, or its icon when there is none. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { PictureTries } from '#lib/pictureTries.svelte.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let {
    entry,
    photo = false,
  }: {
    entry: MediaEntry;
    /** A square tile, filled by the picture. */
    photo?: boolean;
  } = $props();

  const tries = new PictureTries();
  const src = $derived(entry.thumb_url === tries.failed ? null : entry.thumb_url);
</script>

<span
  class="flex w-full items-center justify-center overflow-hidden rounded-control bg-surface-2 {photo
    ? 'aspect-square'
    : entry.poster
      ? 'aspect-2/3'
      : 'aspect-video'}"
>
  {#if src}
    <img
      {src}
      alt=""
      loading="lazy"
      decoding="async"
      class="h-full w-full {photo ? 'object-cover' : 'object-contain'}"
      onerror={() => tries.failedToLoad(src)}
    />
  {:else}
    <Icon name={entry.is_dir ? 'folder' : photo ? 'image' : 'film'} size={32} class="text-fg-3" />
  {/if}
</span>
