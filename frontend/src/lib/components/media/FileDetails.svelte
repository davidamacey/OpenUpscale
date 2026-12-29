<script lang="ts">
  import { onMount, type Snippet } from 'svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import MediaPicture from './MediaPicture.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatTime } from '#lib/format.js';
  import type { MediaEntry, MediaInfo } from '#lib/api/types.js';

  let {
    root,
    entry,
    children,
  }: { root: string; entry: MediaEntry; children: Snippet<[MediaInfo]> } = $props();
  const path = $derived(entry.path);

  let info = $state<MediaInfo | null>(null);
  let error = $state('');

  async function load() {
    error = '';
    try {
      info = await api.mediaInfo(root, path);
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => void load());
</script>

<div class="space-y-3">
  <div class={entry.poster ? 'mx-auto w-40' : ''}>
    <MediaPicture {entry} />
  </div>
  <div>
    <h2 class="text-title font-semibold break-all">{entry.title ?? entry.name}</h2>
    {#if entry.title}
      <p class="text-meta break-all text-fg-3">
        {entry.subtitle ? `${entry.subtitle}, ` : ''}{entry.name}
      </p>
    {/if}
  </div>
  {#if entry.summary}<p class="text-body text-fg-2">{entry.summary}</p>{/if}
  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else if info}
    <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-body">
      <dt class="text-fg-3">Size</dt>
      <dd>{info.width} x {info.height}, pixel shape {info.sample_aspect_ratio}</dd>
      <dt class="text-fg-3">Length</dt>
      <dd>{formatTime(info.duration_s)}</dd>
      <dt class="text-fg-3">Video</dt>
      <dd>{info.video_codec}, {info.frame_rate} fps</dd>
      <dt class="text-fg-3">Audio</dt>
      <dd>{info.audio_codecs.join(', ') || 'none'}</dd>
    </dl>
  {/if}
</div>
{#if info}
  {@render children(info)}
{:else if !error}
  <p class="text-body text-fg-2" role="status">Reading the file</p>
{/if}
