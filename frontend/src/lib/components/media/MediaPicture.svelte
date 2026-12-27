<!-- The picture of a video or folder, or its icon when there is none. -->
<script lang="ts">
  import { onDestroy } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import { retryDelay } from '#lib/picture.js';
  import type { MediaEntry } from '#lib/api/types.js';

  let { entry }: { entry: MediaEntry } = $props();

  let failed = $state<string | null>(null);
  let tries = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let gone = false;
  const src = $derived(entry.thumb_url === failed ? null : entry.thumb_url);

  /** Shows the icon, and the picture later when the server was only busy. */
  async function failedToLoad(url: string) {
    failed = url;
    tries += 1;
    const delay = await retryDelay(url, tries);
    if (delay !== null && !gone) timer = setTimeout(() => (failed = null), delay);
  }

  onDestroy(() => {
    gone = true;
    clearTimeout(timer);
  });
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
      onerror={() => failedToLoad(src)}
    />
  {:else}
    <Icon name={entry.is_dir ? 'folder' : 'film'} size={32} class="text-fg-3" />
  {/if}
</span>
