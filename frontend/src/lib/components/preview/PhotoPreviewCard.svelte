<!-- The settings of one version of a photo, and what can be done with them: upscale it, or go on with them. -->
<script lang="ts">
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import Icon from '../ui/Icon.svelte';
  import PhotoChips from '../photos/PhotoChips.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes, formatDuration, formatRange } from '#lib/format.js';
  import { queuedNote } from '#lib/jobs.js';
  import { photoWork } from '#lib/stores/photoWork.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { PreviewOutput } from '#lib/api/types.js';

  let { previewId, output, engine }: { previewId: string; output: PreviewOutput; engine: string } =
    $props();

  const id = $props.id();
  const chosen = $derived(photoWork.chosen.length);
  let busy = $state(false);
  let queued = $state(false);

  async function queue() {
    busy = true;
    try {
      toast.success(queuedNote(await api.queuePreview(previewId, output.id), 'photo'));
      queued = true;
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  async function use() {
    const { scale, photo_settings } = output;
    if (!scale || !photo_settings) return;
    photoWork.use({ scale, engine: output.engine, settings: photo_settings });
    await goto(resolve('/photos'));
  }
</script>

<article class="surface flex flex-col gap-2 p-4" aria-labelledby={id}>
  <h2 {id} class="text-title font-semibold break-words">{output.label}</h2>
  <div class="flex flex-wrap gap-1">
    <span class="chip">{engine}</span>
    <PhotoChips scale={output.scale} settings={output.photo_settings} />
  </div>
  {#if output.note}<p class="text-body break-words text-warn-text">{output.note}</p>{/if}
  {#if output.time_s && output.size_bytes}
    <p class="text-body text-fg-2">
      The whole photo: roughly {formatRange(output.time_s, formatDuration)}, and
      {formatRange(output.size_bytes, formatBytes)}
    </p>
  {/if}
  <div class="mt-auto flex flex-wrap gap-2">
    {#if queued}
      <a class="btn" href={resolve('/photos')}>See it on Photos</a>
    {:else if output.can_queue}
      <button type="button" class="btn btn-primary" disabled={busy} onclick={queue}>
        <Icon name="list" /> Upscale this photo
      </button>
    {/if}
    {#if output.can_queue && chosen}
      <button type="button" class="btn" onclick={use}>
        {chosen > 1 ? `Use for all ${chosen} chosen` : 'Use these settings'}
      </button>
    {/if}
  </div>
</article>
