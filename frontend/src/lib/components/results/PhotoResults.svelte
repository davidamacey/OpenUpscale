<!-- Finished photos, newest first. What failed goes before them, with the reason. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import FoundJobs from '../queue/FoundJobs.svelte';
  import JobCard from '../queue/JobCard.svelte';
  import ResultTile from './ResultTile.svelte';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { labelOf } from '#lib/choices.js';
  import type { JobSummary } from '#lib/api/types.js';

  let { nameOf }: { nameOf: (engine: string) => string } = $props();

  const FILTERS = { media: 'photo', view: 'finished' };
  const ended = (jobs: JobSummary[], status: JobSummary['status']) =>
    jobs.filter((job) => job.status === status);
</script>

<FoundJobs
  filters={FILTERS}
  {nameOf}
  empty={{
    icon: 'image',
    title: 'No finished photos yet',
    description: 'Pick photos and queue them. Each appears here beside its original.',
  }}
>
  {#snippet children(jobs, update)}
    {#each ended(jobs, 'failed') as job (job.id)}
      <JobCard {job} engine={nameOf(job.engine)} onchanged={update} />
    {/each}
    <ul class="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] items-start gap-3">
      {#each ended(jobs, 'done') as job (job.id)}
        <li class="min-w-0"><ResultTile {job} /></li>
      {/each}
    </ul>
    {#if ended(jobs, 'cancelled').length}
      <p class="text-meta text-fg-3">
        {ended(jobs, 'cancelled').length}
        {labelOf(optionsStore.all.job_statuses, 'cancelled').toLowerCase()}, not shown here.
        <a class="underline" href={resolve('/queue?status=cancelled&media=photo')}>
          See them in the queue
        </a>
      </p>
    {/if}
  {/snippet}
</FoundJobs>
