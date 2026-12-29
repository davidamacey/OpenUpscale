<!-- How far the videos or photos are that were queued, on the page where they are picked. The Queue has the rest. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { SvelteSet } from 'svelte/reactivity';
  import { resolve } from '$app/paths';
  import BatchProgress from './BatchProgress.svelte';
  import CancelBatch from './CancelBatch.svelte';
  import { api } from '#lib/api/index.js';
  import { formatDuration } from '#lib/format.js';
  import { poll } from '#lib/poll.js';
  import type { Batch, JobSummary, Media, Queue } from '#lib/api/types.js';

  let { media }: { media: Media } = $props();

  let queue = $state.raw<Queue | null>(null);
  let running = $state.raw<JobSummary[]>([]);
  let waiting = $state.raw<JobSummary[]>([]);
  let batches = $state.raw<Batch[]>([]);
  let cancelling = $state<Batch | null>(null);
  /** Batches with a job of this medium since the page opened. A batch does not say of which medium it is. */
  const followed = new SvelteSet<string>();

  const active = (batch: Batch) => batch.queued + batch.running > 0;
  const held = $derived(waiting.find((job) => job.waits_for)?.waits_for);

  export async function refresh(): Promise<void> {
    const [state, now, next] = await Promise.all([
      api.queue(),
      api.jobs(null, { media, view: 'now' }),
      api.jobs(null, { media, view: 'waiting' }),
    ]);
    for (const job of [...now.items, ...next.items]) if (job.batch) followed.add(job.batch.id);
    if (followed.size) {
      batches = (await api.batches()).items.filter((batch) => followed.has(batch.id));
    }
    [queue, running, waiting] = [state, now.items, next.items];
  }

  // The Queue page says it when the API cannot be reached, and so does the bar above every page.
  onMount(() => poll(() => refresh().then(() => true), 3000));
</script>

{#if batches.length}
  <section class="surface mb-5 space-y-3 p-4" aria-label="In the queue">
    {#each batches as batch (batch.id)}
      <BatchProgress
        {batch}
        {media}
        running={running.find((job) => job.batch?.id === batch.id)}
        oncancel={() => (cancelling = batch)}
      />
    {/each}
    {#if batches.some(active) && queue}
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-body text-fg-2">
        {#if queue.hold}
          <p class="text-warn-text">On hold: {queue.hold}.</p>
        {:else if held}
          <p class="text-warn-text">Waiting: {held}.</p>
        {:else if !running.length}
          <p>Waiting for a graphics card that is free.</p>
        {/if}
        {#if queue.waiting_s !== null}
          <p>All that waits takes about {formatDuration(queue.waiting_s)}.</p>
        {/if}
        <a class="ml-auto text-accent-text underline" href={resolve('/queue')}>Open the queue</a>
      </div>
    {/if}
  </section>
{/if}

{#if cancelling}
  <CancelBatch
    batch={cancelling}
    oncancelled={() => void refresh()}
    onclose={() => (cancelling = null)}
  />
{/if}
