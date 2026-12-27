<!-- Has the video measured, and shows what that suggests and why. Changes nothing until it is asked to. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labelsOf } from '#lib/choices.js';
  import { poll } from '#lib/poll.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { MediaScan, Preset, Suggestion } from '#lib/api/types.js';

  let {
    root,
    path,
    presets,
    onuse,
  }: {
    root: string;
    path: string;
    presets: Preset[];
    onuse: (suggestion: Suggestion) => void;
  } = $props();

  let scan = $state<MediaScan | null>(null);
  let stop = () => {};
  const busy = $derived(scan?.status === 'queued' || scan?.status === 'running');
  const found = $derived(scan?.suggestion ?? null);
  const what = $derived.by(() => {
    if (!found) return '';
    const name = presets.find((preset) => preset.id === found.preset_id)?.name ?? found.preset_id;
    const steps = labelsOf(optionsStore.all.cleanups, found.cleanup).toLowerCase();
    return steps ? `${name}, with ${steps}` : name;
  });

  function watch() {
    stop();
    stop = poll(async () => {
      scan = await api.mediaScan(root, path);
      return busy;
    }, 2000);
  }

  async function start() {
    try {
      scan = await api.startMediaScan(root, path);
      if (busy) watch();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  onMount(() => {
    watch();
    return () => stop();
  });
</script>

<div class="space-y-1" aria-live="polite">
  {#if found}
    <p class="text-meta text-fg-2">Suggested for this video</p>
    <p class="text-body font-semibold">{what}</p>
    <ul class="list-disc space-y-1 pl-5 text-meta text-fg-2">
      {#each found.reasons as reason (reason)}<li>{reason}</li>{/each}
    </ul>
    <button type="button" class="btn-sm" onclick={() => onuse(found)}>Use these</button>
  {:else if busy}
    <p class="text-meta text-fg-2">Looking at a few seconds in five places</p>
  {:else}
    {#if scan?.note}<p class="text-meta text-warn-text">{scan.note}</p>{/if}
    <button type="button" class="btn-sm" onclick={start}>Suggest settings</button>
  {/if}
</div>
