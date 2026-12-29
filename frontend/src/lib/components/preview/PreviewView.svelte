<!-- One preview: wait for it, compare its settings in step, and queue the whole video with one of them. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import PageHeader from '../ui/PageHeader.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import SyncedViewer from '../viewer/SyncedViewer.svelte';

  import PhotoPreviewCard from './PhotoPreviewCard.svelte';
  import PreviewCard from './PreviewCard.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { clipText } from '#lib/clipText.js';
  import { poll } from '#lib/poll.js';
  import { photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Preview } from '#lib/api/types.js';

  let { id }: { id: string } = $props();

  let preview = $state<Preview | null>(null);
  let engines = $state<Engine[]>([]);
  let error = $state('');
  let broken = $state<Record<string, boolean>>({});
  let stop = () => {};

  const isLive = $derived(preview?.status === 'queued' || preview?.status === 'running');
  const photo = $derived(preview?.media === 'photo');
  const shown = $derived(
    preview?.outputs.filter((output) => output.video_url ?? output.picture_url) ?? []
  );
  const made = $derived(preview?.outputs.filter((output) => output.status === 'done').length ?? 0);
  const nameOf = (engine: string) => engines.find((e) => e.id === engine)?.name ?? engine;

  function watch() {
    stop();
    // Stops when it is made, which leaves a playing viewer alone.
    stop = poll(async () => {
      try {
        const next = await api.preview(id);
        if (next.media === 'photo' && !photoOptionsStore.data) await photoOptionsStore.load();
        preview = next;
        error = '';
      } catch (err) {
        error = errorText(err);
      }
      return isLive;
    }, 2000);
  }

  async function cancel() {
    try {
      preview = await api.cancelPreview(id);
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  onMount(() => {
    watch();
    api.engines().then(
      (list) => (engines = list),
      (err: unknown) => toast.error(errorText(err))
    );
    return () => stop();
  });
</script>

{#if error}<ErrorState message={error} onretry={watch} />{/if}

{#if preview}
  <PageHeader title="Preview" description={clipText(preview)}>
    {#snippet actions()}
      {#if photo}
        <a href={resolve('/photos')} class="btn">Photos</a>
      {:else}
        <a href={resolve('/videos')} class="btn">Videos</a>
      {/if}
    {/snippet}
  </PageHeader>

  {#if isLive}
    <div class="surface flex flex-wrap items-center gap-3 p-4">
      <div class="min-w-0 flex-1 space-y-2">
        <p class="text-body text-fg-2" role="status">
          {preview.status === 'queued'
            ? (preview.waits_for ?? 'It starts in a moment.')
            : `Making version ${Math.min(made + 1, preview.outputs.length)} of ${preview.outputs.length}.`}
          This page opens the comparison by itself.
        </p>
        <progress
          class="progress"
          aria-label="Versions made"
          max={preview.outputs.length}
          value={made}
        ></progress>
      </div>
      <button type="button" class="btn" onclick={cancel}><Icon name="x" /> Cancel</button>
    </div>
  {:else if preview.status === 'cancelled'}
    <EmptyState icon="x" title="Cancelled" />
  {:else if preview.hidden}
    <EmptyState
      icon="columns-2"
      title="This part is in a blind round"
      description="The preview names its models, so it is hidden until the scores of that round are saved."
    />
  {:else if preview.status === 'failed'}
    <EmptyState
      icon="triangle-alert"
      title="The preview failed"
      description={preview.note ?? undefined}
    />
  {:else}
    <SyncedViewer
      label="Preview viewer"
      media={preview.media}
      clip={{ ...preview, outputs: shown }}
      start={{ shown: shown.length - 1, layout: 'wipe', against: shown[0].id }}
      bind:broken
    />
    <p class="my-3 text-meta text-fg-3">
      {photo
        ? 'Pictures for the browser, without loss: they show what the model does, not how the file is compressed.'
        : 'Copies for the browser: they show what the model and the motion repair do, not how the file is compressed.'}
      A preview is not a blind result and counts for nothing in Judge.
    </p>
  {/if}
  {#if !isLive && preview.status !== 'cancelled'}
    <div class="card-grid mt-4">
      {#each preview.outputs as output (output.id)}
        {#if photo}
          <PhotoPreviewCard previewId={preview.id} {output} engine={nameOf(output.engine)} />
        {:else}
          <PreviewCard previewId={preview.id} {output} engine={nameOf(output.engine)} />
        {/if}
      {/each}
    </div>
  {/if}
{:else if !error}
  <Skeleton />
{/if}
