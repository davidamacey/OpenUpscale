<!-- The settings of one version, what the whole video would take with them, and the button that queues it. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import Icon from '../ui/Icon.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labelOf, labelsOf } from '#lib/choices.js';
  import { formatBytes, formatDuration, formatRange } from '#lib/format.js';
  import { queuedNote } from '#lib/jobs.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { PreviewOutput } from '#lib/api/types.js';

  let { previewId, output, engine }: { previewId: string; output: PreviewOutput; engine: string } =
    $props();

  const id = $props.id();
  const options = optionsStore.all;
  const written = $derived(output.output_settings);
  let busy = $state(false);
  let queued = $state(false);

  async function queue() {
    busy = true;
    try {
      toast.success(queuedNote(await api.queuePreview(previewId, output.id)));
      queued = true;
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<article class="surface flex flex-col gap-2 p-4" aria-labelledby={id}>
  <h2 {id} class="text-title font-semibold break-words">{output.label}</h2>
  <div class="flex flex-wrap gap-1">
    <span class="chip">{engine}</span>
    <span class="chip">{output.height}p</span>
    {#if output.aspect !== 'source'}<span class="chip">{output.aspect}</span>{/if}
    {#if output.cleanup.length}
      <span class="chip">{labelsOf(options.cleanups, output.cleanup)}</span>
    {/if}
    {#if written}
      <span class="chip">{labelOf(options.codecs, written.codec)}</span>
      <span class="chip">{labelOf(options.qualities, written.quality)}</span>
    {/if}
  </div>
  {#if output.note}<p class="text-body break-words text-warn-text">{output.note}</p>{/if}
  {#if output.time_s && output.size_bytes}
    <p class="text-body text-fg-2">
      The whole file: roughly {formatRange(output.time_s, formatDuration)}, and
      {formatRange(output.size_bytes, formatBytes)}
    </p>
  {/if}
  {#if queued}
    <a class="btn mt-auto self-start" href={resolve('/queue')}>See the queue</a>
  {:else if output.can_queue}
    <button type="button" class="btn mt-auto self-start" disabled={busy} onclick={queue}>
      <Icon name="list" /> Queue the whole file with these settings
    </button>
  {/if}
</article>
