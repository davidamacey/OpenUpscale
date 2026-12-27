<!-- The queue without a search: what runs now, what waits in its order, and what is finished. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import JobCard from './JobCard.svelte';
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import EmptyState from '../ui/EmptyState.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import LoadMore from '../ui/LoadMore.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatDuration } from '#lib/format.js';
  import { byBatch } from '#lib/jobs.js';
  import { PagedList } from '#lib/pagedList.svelte.js';
  import { poll } from '#lib/poll.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Batch, JobSummary, Queue } from '#lib/api/types.js';

  let { nameOf, waiting = $bindable() }: { nameOf: (engine: string) => string; waiting: number } =
    $props();

  const listOf = (view: 'waiting' | 'finished') =>
    new PagedList<JobSummary>(
      (cursor) => api.jobs(cursor, { view }),
      (job) => job.id
    );
  const next = listOf('waiting');
  const finished = listOf('finished');
  let queue = $state<Queue | null>(null);
  let running = $state<JobSummary[]>([]);
  let batches = $state<Batch[]>([]);
  let cancelling = $state<Batch | null>(null);
  let error = $state('');
  const groups = $derived(
    byBatch(next.items).map((group) => ({
      jobs: group.jobs,
      whole: batches.find((b) => b.id === group.batch?.id && b.queued + b.running > 1),
    }))
  );
  /** What the lists were asked for at: they are asked again only when that has changed. */
  let seen = '';

  async function load() {
    try {
      const [state, now] = await Promise.all([api.queue(), api.jobs(null, { view: 'now' })]);
      const mark = JSON.stringify([state.waiting, now.items.map((job) => job.id)]);
      if (mark !== seen) {
        const [active] = await Promise.all([api.activeBatches(), next.reload(), finished.reload()]);
        batches = active.items;
        seen = mark;
      }
      running = now.items;
      queue = state;
      waiting = state.waiting;
      error = '';
    } catch (err) {
      error = errorText(err);
    }
  }

  function reload() {
    seen = '';
    void load();
  }

  async function change(work: () => Promise<unknown>) {
    try {
      await work();
    } catch (err) {
      toast.error(errorText(err));
    }
    reload();
  }

  function cancelBatch() {
    const id = cancelling?.id;
    cancelling = null;
    if (id) void change(() => api.cancelBatch(id));
  }

  onMount(() => poll(() => load().then(() => true), 3000));
</script>

{#snippet cards(jobs: JobSummary[])}
  {#each jobs as job (job.id)}
    <JobCard {job} engine={nameOf(job.engine)} onchanged={reload} />
  {/each}
{/snippet}

{#if error}<ErrorState message={error} />{/if}
{#if queue}
  <div class="surface flex flex-wrap items-center gap-2 p-3">
    <p class="mr-auto text-body text-fg-2">
      {#if queue.hold}<span class="chip chip-warn">On hold</span> {queue.hold}.{/if}
      {queue.free_disk_gb} GB free for finished files.
    </p>
    <button type="button" class="btn" onclick={() => change(() => api.pauseQueue(!queue?.paused))}>
      <Icon name={queue.paused ? 'play' : 'pause'} />
      {queue.paused ? 'Resume the queue' : 'Pause after this video'}
    </button>
    {#if queue.paused}
      <p class="basis-full text-meta text-fg-3">Blind rounds and the smoke test still run.</p>
    {/if}
  </div>

  {#if !running.length && !next.items.length && !finished.items.length}
    <EmptyState icon="list" title="The queue is empty" />
  {/if}

  {#if running.length}
    <section class="space-y-3">
      <h2 class="text-title font-semibold">Now</h2>
      {@render cards(running)}
      <p class="text-meta text-fg-3">Cancelling loses what is done of a video so far.</p>
    </section>
  {/if}

  {#if next.items.length}
    <section class="space-y-3">
      <h2 class="text-title font-semibold">
        Waiting: {queue.waiting}{queue.waiting_s === null
          ? ''
          : `, about ${formatDuration(queue.waiting_s)}`}
      </h2>
      {#each groups as { jobs, whole } (jobs[0].id)}
        {#if whole}
          <div class="flex flex-wrap items-center gap-2 pt-1">
            <h3 class="mr-auto text-body break-all">
              {whole.label}: {whole.queued} waiting, {whole.done} done{whole.failed
                ? `, ${whole.failed} failed`
                : ''}
            </h3>
            <button type="button" class="btn-sm" onclick={() => (cancelling = whole)}>
              Cancel all of these
            </button>
          </div>
        {/if}
        {@render cards(jobs)}
      {/each}
      <LoadMore list={next} />
    </section>
  {/if}

  {#if finished.items.length}
    <section class="space-y-3">
      <h2 class="text-title font-semibold">Finished</h2>
      {@render cards(finished.items)}
      <LoadMore list={finished} />
    </section>
  {/if}
{:else if !error}
  <Skeleton />
{/if}

{#if cancelling}
  <ConfirmDialog
    title="Cancel {cancelling.label}?"
    message="{cancelling.queued} waiting and {cancelling.running} running videos are cancelled. Finished files stay."
    confirmLabel="Cancel them"
    cancelLabel="Keep them"
    onconfirm={cancelBatch}
    oncancel={() => (cancelling = null)}
  />
{/if}
