<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import FoundJobs from '#lib/components/queue/FoundJobs.svelte';
  import WholeQueue from '#lib/components/queue/WholeQueue.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import FilterSelect from '#lib/components/ui/FilterSelect.svelte';
  import SearchBox from '#lib/components/ui/SearchBox.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { labels } from '#lib/choices.js';
  import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import type { Engine } from '#lib/api/types.js';

  const MEDIA = { video: 'Videos', photo: 'Photos' };
  const statuses = labels(optionsStore.all.job_statuses);
  const filters = new UrlFilters('/queue', {
    q: null,
    media: Object.keys(MEDIA),
    status: Object.keys(statuses),
  });
  let engines = $state<Engine[]>([]);
  let waiting = $state(0);
  const nameOf = (id: string) => engines.find((e) => e.id === id)?.name ?? id;

  onMount(() => {
    // For the words of what is made of a photo.
    void photoOptionsStore.load();
    api.engines().then(
      (list) => (engines = list),
      (err: unknown) => toast.error(errorText(err))
    );
  });
</script>

<PageShell title={waiting ? `Queue (${waiting} waiting)` : 'Queue'}>
  <PageHeader
    title="Queue"
    description="What is being upscaled. Each card takes one video at a time. Photos can run beside it."
  >
    {#snippet actions()}
      <a href={resolve('/videos')} class="btn">Add videos</a>
      <a href={resolve('/photos')} class="btn">Add photos</a>
    {/snippet}
  </PageHeader>

  <div class="space-y-4">
    <div class="flex flex-wrap items-center gap-2" role="search">
      <SearchBox
        label="Search the queue"
        value={filters.values.q ?? ''}
        onsearch={(text) => filters.set('q', text)}
      />
      <FilterSelect
        label="Videos or photos"
        all="Videos and photos"
        options={MEDIA}
        value={filters.values.media}
        onchange={(value) => filters.set('media', value)}
      />
      <FilterSelect
        label="Status"
        all="Any status"
        options={statuses}
        value={filters.values.status}
        onchange={(value) => filters.set('status', value)}
      />
    </div>
    {#if filters.any}
      <FoundJobs filters={filters.values} {nameOf} />
    {:else}
      <WholeQueue {nameOf} bind:waiting />
    {/if}
  </div>
</PageShell>
