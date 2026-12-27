<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { resolve } from '$app/paths';
  import JobCard from '#lib/components/JobCard.svelte';
  import LoadMore from '#lib/components/ui/LoadMore.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import FilterSelect from '#lib/components/ui/FilterSelect.svelte';
  import SearchBox from '#lib/components/ui/SearchBox.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labels } from '#lib/choices.js';
  import { isActive } from '#lib/jobs.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { poll } from '#lib/poll.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import type { Engine, Job } from '#lib/api/types.js';

  const statuses = labels(optionsStore.all.job_statuses);
  const filters = new UrlFilters('/queue', { q: null, status: Object.keys(statuses) });
  const list = new PagedList(
    (cursor) => api.jobs(cursor, filters.values),
    (job) => job.id,
    { active: isActive, one: api.job }
  );
  let engines = $state<Engine[]>([]);
  let loaded = $state(false);
  let error = $state('');

  async function load(ask: () => Promise<void>): Promise<boolean> {
    try {
      await ask();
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
  });

  // Another search begins again; between searches only what changed is asked for.
  $effect(() => {
    let ask = list.restart;
    void filters.values;
    return untrack(() =>
      poll(() => {
        const now = ask;
        ask = () => list.refresh();
        return load(now);
      }, 3000)
    );
  });
</script>

<PageShell title="Queue">
  <PageHeader title="Queue" description="Upscale jobs, newest first.">
    {#snippet actions()}
      <a href={resolve('/videos')} class="btn btn-primary">Add videos</a>
    {/snippet}
  </PageHeader>

  <div class="space-y-3">
    <div class="flex flex-wrap items-center gap-2" role="search">
      <SearchBox
        label="Search the queue"
        value={filters.values.q ?? ''}
        onsearch={(text) => filters.set('q', text)}
      />
      <FilterSelect
        label="Status"
        all="Any status"
        options={statuses}
        value={filters.values.status}
        onchange={(value) => filters.set('status', value)}
      />
    </div>
    {#if error}<ErrorState message={error} />{/if}
    {#if !loaded && !error}
      <Skeleton />
    {:else if loaded && !list.items.length}
      <EmptyState icon="list" title={filters.any ? 'Nothing matches' : 'The queue is empty'} />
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
