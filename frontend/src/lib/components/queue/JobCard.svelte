<!-- One video or photo of the queue: what is made of it, how far it is, and what can be done with it now. -->
<script lang="ts">
  import { goto } from '$app/navigation';
  import { resolve } from '$app/paths';
  import Icon from '../ui/Icon.svelte';
  import PhotoChips from '../photos/PhotoChips.svelte';
  import LogView from '../LogView.svelte';
  import DownloadButton from '../results/DownloadButton.svelte';
  import { api, jobFile } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labelOf, labelsOf } from '#lib/choices.js';
  import { formatBytes, formatDate } from '#lib/format.js';
  import { isActive, progressText } from '#lib/jobs.js';
  import { poll } from '#lib/poll.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Job, JobSummary } from '#lib/api/types.js';

  let {
    job,
    engine,
    onchanged,
  }: { job: JobSummary; engine: string; onchanged: (job: Job) => void } = $props();

  const TONE = {
    queued: '',
    running: 'chip-warn',
    done: 'chip-success',
    failed: 'chip-danger',
    cancelled: '',
  };
  const options = optionsStore.all;
  const progress = $derived(job.progress);
  let open = $state(false);
  let log = $state('');
  let busy = $state(false);

  // The list comes without logs, so it is asked for while it is open, and again while it can grow.
  $effect(() => {
    if (!open) return;
    const { id, status } = job;
    return poll(async () => {
      log = (await api.job(id)).log;
      return status === 'running';
    }, 3000);
  });

  async function check() {
    busy = true;
    try {
      const { id } = await api.previewJob(job.id);
      await goto(resolve('/previews/[id]', { id }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  async function act(action: (id: string) => Promise<Job>) {
    busy = true;
    try {
      onchanged(await action(job.id));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<article class="surface space-y-2 p-3">
  <div class="flex flex-wrap items-center gap-2">
    <h3 class="min-w-0 flex-1 basis-full text-body font-semibold break-all sm:basis-0">
      {job.source}
    </h3>
    {#if job.preset && job.preset !== engine}<span class="chip">{job.preset}</span>{/if}
    <span class="chip">{engine}</span>
    {#if job.media === 'photo'}
      <PhotoChips scale={job.scale} settings={job.photo_settings} />
    {:else}
      <span class="chip">{job.height}p</span>
    {/if}
    {#if job.motion && job.motion !== 'auto'}
      <span class="chip">{labelOf(options.motions, job.motion)}</span>
    {/if}
    {#if job.aspect !== 'source'}<span class="chip">{job.aspect}</span>{/if}
    {#if job.cleanup.length}
      <span class="chip">{labelsOf(options.cleanups, job.cleanup)}</span>
    {/if}
    {#if job.output_settings}
      <span class="chip">{labelOf(options.containers, job.output_settings.container)}</span>
    {/if}
    {#if job.runs_on !== null}
      <span class="chip">On card {job.runs_on}</span>
    {:else if job.card !== null}
      <span class="chip">Only card {job.card}</span>
    {/if}
    <span class="chip {TONE[job.status]}">{labelOf(options.job_statuses, job.status)}</span>
    <span class="text-meta text-fg-3">{formatDate(job.finished_at ?? job.created_at)}</span>
  </div>

  {#if progress}
    <div class="space-y-1">
      <p class="text-body text-fg-2">{progressText(job, progress)}</p>
      {#if progress.frames_total}
        <progress
          class="progress"
          aria-label="Progress of {job.source}"
          max={progress.frames_total}
          value={progress.frames_done}
        ></progress>
      {/if}
    </div>
  {/if}
  {#if job.waits_for}
    <p class="text-body text-warn-text">Waiting: {job.waits_for}.</p>
  {/if}
  {#if job.note}<p class="text-body break-words text-fg-2">{job.note}</p>{/if}
  {#if job.output}
    <p class="text-meta break-all text-fg-2">
      Output: <code>{job.output}</code>{job.output_bytes
        ? `, ${formatBytes(job.output_bytes)}`
        : ''}
    </p>
  {/if}

  <div class="flex flex-wrap gap-2">
    {#if job.status === 'queued'}
      <button type="button" class="btn-sm" disabled={busy} onclick={() => act(api.moveJobToTop)}>
        Move to top
      </button>
    {:else}
      <button
        type="button"
        class="btn-sm btn-ghost"
        aria-expanded={open}
        onclick={() => (open = !open)}
      >
        {open ? 'Hide log' : 'Show log'}
      </button>
    {/if}
    {#if isActive(job)}
      <button type="button" class="btn-sm" disabled={busy} onclick={() => act(api.cancelJob)}>
        <Icon name="x" size={14} /> Cancel
      </button>
    {:else if job.output && job.media === 'photo'}
      <a class="btn-sm" href={resolve('/photos/results/[id]', { id: job.id })}>
        <Icon name="columns-2" size={14} /> Before and after
      </a>
    {:else if job.output}
      <button type="button" class="btn-sm" disabled={busy} onclick={check}>
        <Icon name="columns-2" size={14} /> Check the result
      </button>
    {:else if job.status !== 'done'}
      <button type="button" class="btn-sm" disabled={busy} onclick={() => act(api.retryJob)}>
        <Icon name="refresh-cw" size={14} /> Try again
      </button>
    {/if}
    {#if job.output && job.status === 'done'}
      <DownloadButton
        small
        url={jobFile(job.id)}
        ask={async () => {
          await api.tryJobFile(job.id);
        }}
      />
    {/if}
  </div>
  {#if open}<LogView text={log || 'Nothing was printed.'} />{/if}
</article>
