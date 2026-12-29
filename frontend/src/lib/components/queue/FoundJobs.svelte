<!-- The jobs that a search or a status finds, newest first. -->
<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import JobCard from './JobCard.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import LoadMore from '../ui/LoadMore.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { isActive } from '#lib/jobs.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { poll } from '#lib/poll.js';
  import type { IconName } from '../ui/iconRegistry';
  import type { JobSummary } from '#lib/api/types.js';

  let {
    filters,
    nameOf,
    empty = { icon: 'list', title: 'Nothing matches' },
    children: shown,
  }: {
    filters: object;
    nameOf: (engine: string) => string;
    empty?: { icon: IconName; title: string; description?: string };
    /** Shows them another way than one card each. */
    children?: Snippet<[JobSummary[], (changed: JobSummary) => void]>;
  } = $props();

  const update = (changed: JobSummary) => list.update([changed]);

  const list = new PagedList<JobSummary>(
    (cursor) => api.jobs(cursor, filters),
    (job) => job.id,
    { active: isActive, one: api.job }
  );
  let loaded = $state(false);
  let error = $state('');

  // Another search begins again; between searches only what changed is asked for.
  $effect(() => {
    let ask = list.restart;
    void filters;
    return untrack(() =>
      poll(async () => {
        const now = ask;
        ask = () => list.refresh();
        try {
          await now();
          loaded = true;
          error = '';
        } catch (err) {
          error = errorText(err);
        }
        return true;
      }, 3000)
    );
  });
</script>

{#if error}<ErrorState message={error} />{/if}
{#if !loaded && !error}
  <Skeleton />
{:else if loaded && !list.items.length}
  <EmptyState {...empty} />
{/if}
{#if shown}
  {@render shown(list.items, update)}
{:else}
  {#each list.items as job (job.id)}
    <JobCard {job} engine={nameOf(job.engine)} onchanged={update} />
  {/each}
{/if}
<LoadMore {list} />
