<!-- One finished photo beside its source: whole, or a part of it at true size. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import DownloadButton from './DownloadButton.svelte';
  import AreaPicker from '../photos/AreaPicker.svelte';
  import PhotoChips from '../photos/PhotoChips.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import PageHeader from '../ui/PageHeader.svelte';
  import Segmented from '../ui/Segmented.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import SyncedViewer from '../viewer/SyncedViewer.svelte';
  import { api, jobFile, jobPicture } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes, formatDate } from '#lib/format.js';
  import { areaAt, MIDDLE, type Point } from '#lib/photoArea.js';
  import { photoSource } from '#lib/photoSource.js';
  import { photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { photoWork } from '#lib/stores/photoWork.svelte.js';
  import type { Area, Engine, Job, PhotoInfo } from '#lib/api/types.js';

  let { id }: { id: string } = $props();

  const VIEWS = [
    { value: 'whole' as const, label: 'Whole photo' },
    { value: 'part' as const, label: 'A part at true size' },
  ];
  /** The pictures are made when they are asked for: not one for every step of a drag. */
  const PAUSE_MS = 400;

  let job = $state.raw<Job | null>(null);
  let engines = $state.raw<Engine[]>([]);
  /** Null when the source cannot be read any more. */
  let info = $state.raw<PhotoInfo | null>(null);
  let error = $state('');
  let view = $state<'whole' | 'part'>('whole');
  let centre = $state<Point>(MIDDLE);
  let shown = $state.raw<Area | null>(null);
  let timer: ReturnType<typeof setTimeout> | undefined;

  const source = $derived(job && photoSource(job.source));
  const area = $derived(info && job?.scale ? areaAt(info, job.scale, centre) : null);
  const part = $derived(view === 'part' ? (shown ?? area) : null);
  const clip = $derived({
    id,
    frame_rate: 0,
    original: { status: 'done' as const, video_url: null },
    original_picture_url: jobPicture(id, 'source', part),
    outputs: [
      {
        id: 'result',
        label: 'Upscaled',
        video_url: null,
        picture_url: jobPicture(id, 'result', part),
      },
    ],
  });

  function move(next: Point) {
    centre = next;
    clearTimeout(timer);
    timer = setTimeout(() => (shown = area), PAUSE_MS);
  }

  async function load() {
    error = '';
    try {
      const [found, models] = await Promise.all([
        api.job(id),
        api.engines(),
        photoOptionsStore.load(),
      ]);
      [job, engines] = [found, models];
    } catch (err) {
      error = errorText(err);
      return;
    }
    const { root, entry } = photoSource(job.source);
    info = await api.photoInfo(root, entry.path).catch(() => null);
  }

  async function again() {
    if (!job?.scale || !job.photo_settings || !source) return;
    photoWork.clear();
    photoWork.toggle(source);
    photoWork.use({ scale: job.scale, engine: job.engine, settings: job.photo_settings });
    await goto(resolve('/photos'));
  }

  onMount(() => {
    void load();
    return () => clearTimeout(timer);
  });
</script>

{#if error}
  <ErrorState message={error} onretry={load} />
{:else if job && source}
  <PageHeader title={source.entry.name} description={job.source}>
    {#snippet actions()}
      <a href={resolve('/photos?view=results')} class="btn">All results</a>
    {/snippet}
  </PageHeader>
  {#if job.status !== 'done'}
    <EmptyState
      icon="image"
      title={job.status === 'queued' || job.status === 'running'
        ? 'Not finished yet'
        : 'There is no result'}
      description={job.note ?? undefined}
    >
      {#snippet action()}
        <a href={resolve('/queue')} class="btn">Open the queue</a>
      {/snippet}
    </EmptyState>
  {:else}
    <div class="grid items-start gap-4 {part ? 'lg:grid-cols-[minmax(0,1fr)_20rem]' : ''}">
      <div class="min-w-0 space-y-4">
        {#if info}
          <div class="max-w-md">
            <Segmented label="What to compare" hidden choices={VIEWS} bind:value={view} />
          </div>
        {/if}
        {#key clip.original_picture_url}
          <SyncedViewer
            label="Before and after"
            media="photo"
            reduced={!part}
            {clip}
            start={{ layout: 'wipe' }}
          />
        {/key}
      </div>
      {#if part && info && area}
        <aside class="surface space-y-2 p-4" aria-label="Part to compare">
          <h2 class="text-title font-semibold">Part to compare</h2>
          <AreaPicker src={jobPicture(id, 'source', null)} photo={info} {area} onmove={move} />
        </aside>
      {/if}
    </div>
    <section class="surface mt-4 space-y-3 p-4" aria-label="The finished file">
      <div class="flex flex-wrap gap-1">
        <span class="chip">
          {engines.find((engine) => engine.id === job?.engine)?.name ?? job.engine}
        </span>
        <PhotoChips scale={job.scale} settings={job.photo_settings} />
        {#if job.output_bytes}<span class="chip">{formatBytes(job.output_bytes)}</span>{/if}
        <span class="chip">{formatDate(job.finished_at ?? job.created_at)}</span>
      </div>
      {#if job.note}<p class="text-body break-words text-fg-2">{job.note}</p>{/if}
      {#if job.output}
        <p class="text-meta break-all text-fg-2">Saved as <code>{job.output}</code></p>
      {/if}
      <div class="flex flex-wrap gap-2">
        <DownloadButton
          url={jobFile(id)}
          ask={async () => {
            await api.tryJobFile(id);
          }}
        />
        <button type="button" class="btn" onclick={again}>
          <Icon name="refresh-cw" /> Again with other settings
        </button>
      </div>
    </section>
  {/if}
{:else}
  <Skeleton />
{/if}
