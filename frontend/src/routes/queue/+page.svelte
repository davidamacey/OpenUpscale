<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import JobCard from '#lib/components/JobCard.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { isActive, mergeJobs } from '#lib/jobs.js';
  import { poll } from '#lib/poll.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Job } from '#lib/api/types.js';

  let jobs = $state<Job[]>([]);
  let engines = $state<Engine[]>([]);
  let cursor = $state<string | null>(null);
  let loaded = $state(false);
  let error = $state('');

  async function refresh(): Promise<boolean> {
    try {
      const page = await api.jobs(null);
      // Running jobs that have dropped off the first page are asked for one by one.
      const seen = new Set(page.items.map((j) => j.id));
      const older = jobs.filter((j) => isActive(j) && !seen.has(j.id));
      const fresh = [...page.items, ...(await Promise.all(older.map((j) => api.job(j.id))))];
      jobs = mergeJobs(jobs, fresh);
      if (!loaded) cursor = page.next_cursor;
      loaded = true;
      error = '';
    } catch (err) {
      error = errorText(err);
    }
    return true;
  }

  async function more() {
    try {
      const page = await api.jobs(cursor);
      const known = new Set(jobs.map((j) => j.id));
      jobs = [...jobs, ...page.items.filter((j) => !known.has(j.id))];
      cursor = page.next_cursor;
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  async function cancel(job: Job) {
    try {
      jobs = mergeJobs(jobs, [await api.cancelJob(job.id)]);
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  onMount(() => {
    api.engines().then(
      (list) => (engines = list),
      (err: unknown) => toast.error(errorText(err))
    );
    return poll(refresh, 3000);
  });
</script>

<PageShell title="Queue">
  <PageHeader title="Queue" description="Upscale jobs, newest first.">
    {#snippet actions()}
      <a href={resolve('/videos')} class="btn btn-primary">Add videos</a>
    {/snippet}
  </PageHeader>

  <div class="space-y-3">
    {#if error}<ErrorState message={error} />{/if}
    {#if !loaded && !error}
      <Skeleton />
    {:else if loaded && !jobs.length}
      <EmptyState icon="list" title="The queue is empty" />
    {/if}
    {#each jobs as job (job.id)}
      <JobCard
        {job}
        engine={engines.find((e) => e.id === job.engine)?.name ?? job.engine}
        oncancel={() => cancel(job)}
      />
    {/each}
    {#if cursor}<button type="button" class="btn" onclick={more}>Load more</button>{/if}
  </div>
</PageShell>
