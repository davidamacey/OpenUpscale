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
  /** Those that had work to do since the page opened: they stay in sight when they are done. */
  const followed = new SvelteSet<string>();
  /** Of the others, the newest. */
  const EARLIER = 10;

  const active = (batch: Batch) => batch.queued + batch.running > 0;
  const shown = $derived(batches.filter((batch) => followed.has(batch.id)));
  const earlier = $derived(
    batches.filter((batch) => !followed.has(batch.id) && batch.done).slice(0, EARLIER)
  );
  const held = $derived(waiting.find((job) => job.waits_for)?.waits_for);

  export async function refresh(): Promise<void> {
    const [state, now, next, all] = await Promise.all([
      api.queue(),
      api.jobs(null, { media, view: 'now' }),
      api.jobs(null, { media, view: 'waiting' }),
      api.batches(),
    ]);
    batches = all.items.filter((batch) => batch.media === media);
    for (const batch of batches) if (active(batch)) followed.add(batch.id);
    [queue, running, waiting] = [state, now.items, next.items];
  }

  // The Queue page says it when the API cannot be reached, and so does the bar above every page.
  onMount(() => poll(() => refresh().then(() => true), 3000));
</script>

{#snippet progress(batch: Batch)}
  <BatchProgress
    {batch}
    {media}
    running={running.find((job) => job.batch?.id === batch.id)}
    oncancel={() => (cancelling = batch)}
  />
{/snippet}

{#if shown.length}
  <section class="surface mb-5 space-y-3 p-4" aria-label="In the queue">
    {#each shown as batch (batch.id)}{@render progress(batch)}{/each}
    {#if shown.some(active) && queue}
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

{#if earlier.length}
  <details class="surface mb-5 p-4">
    <summary class="cursor-pointer text-body text-fg-2">
      Finished before: {earlier.length === EARLIER ? `the last ${EARLIER}` : earlier.length}
    </summary>
    <div class="mt-3 space-y-3">
      {#each earlier as batch (batch.id)}{@render progress(batch)}{/each}
    </div>
  </details>
{/if}

{#if cancelling}
  <CancelBatch
    batch={cancelling}
    oncancelled={() => void refresh()}
    onclose={() => (cancelling = null)}
  />
{/if}
