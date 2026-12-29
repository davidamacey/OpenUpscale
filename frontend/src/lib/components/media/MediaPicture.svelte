<!-- The picture of a video or folder, or its icon when there is none. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { PictureTries } from '#lib/pictureTries.svelte.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let { entry }: { entry: MediaEntry } = $props();

  const tries = new PictureTries();
  const src = $derived(entry.thumb_url === tries.failed ? null : entry.thumb_url);
</script>

<span
  class="flex w-full items-center justify-center overflow-hidden rounded-control bg-surface-2 {entry.poster
    ? 'aspect-2/3'
    : 'aspect-video'}"
>
  {#if src}
    <img
      {src}
      alt=""
      loading="lazy"
      decoding="async"
      class="h-full w-full object-contain"
      onerror={() => tries.failedToLoad(src)}
    />
  {:else}
    <Icon name={entry.is_dir ? 'folder' : 'film'} size={32} class="text-fg-3" />
  {/if}
</span>
