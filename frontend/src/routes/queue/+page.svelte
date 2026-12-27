<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import JobCard from '#lib/components/JobCard.svelte';
  import LoadMore from '#lib/components/ui/LoadMore.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { isActive } from '#lib/jobs.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { poll } from '#lib/poll.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Job } from '#lib/api/types.js';

  const list = new PagedList(api.jobs, (job) => job.id, { active: isActive, one: api.job });
  let engines = $state<Engine[]>([]);
  let loaded = $state(false);
  let error = $state('');

  async function refresh(): Promise<boolean> {
    try {
      await list.refresh();
      loaded = true;
      error = '';
    } catch (err) {
      error = errorText(err);
    }
    return true;
  }

  async function cancel(job: Job) {
    try {
      list.update([await api.cancelJob(job.id)]);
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
    {:else if loaded && !list.items.length}
      <EmptyState icon="list" title="The queue is empty" />
    {/if}
    {#each list.items as job (job.id)}
      <JobCard
        {job}
        engine={engines.find((e) => e.id === job.engine)?.name ?? job.engine}
        oncancel={() => cancel(job)}
      />
    {/each}
    <LoadMore {list} />
  </div>
</PageShell>
