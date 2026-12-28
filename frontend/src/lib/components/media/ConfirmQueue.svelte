<!-- What queueing a folder, season or show would do, before it is done. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import Modal from '../Modal.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { videos } from '#lib/jobs.js';
  import type { JobRequest, QueuePlan } from '#lib/api/types.js';

  let {
    name,
    request,
    onconfirm,
    oncancel,
  }: { name: string; request: JobRequest; onconfirm: () => void; oncancel: () => void } = $props();

  let plan = $state<QueuePlan | null>(null);
  let error = $state('');

  const leftOut = $derived.by(() => {
    if (!plan) return [];
    const { finished, hd, already, skipped, too_long } = plan;
    const lines: [number, string][] = [
      [finished, finished === 1 ? 'has an upscale already' : 'have an upscale already'],
      [hd, hd === 1 ? 'is HD already' : 'are HD already'],
      [already, already === 1 ? 'is in the queue already' : 'are in the queue already'],
      [skipped, skipped === 1 ? 'has an unreadable file name' : 'have an unreadable file name'],
      [
        too_long,
        too_long === 1
          ? 'has a file name too long to upscale: shorten it'
          : 'have file names too long to upscale: shorten them',
      ],
    ];
    return lines.filter(([number]) => number).map((line) => line.join(' '));
  });

  async function load() {
    error = '';
    try {
      plan = await api.planJobs(request);
    } catch (err) {
      error = errorText(err);
    }
  }

  onMount(() => void load());
</script>

<Modal title="Queue {name}?" onclose={oncancel}>
  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else if plan}
    <div class="space-y-2 text-body text-fg-2">
      <p>{plan.new ? `${videos(plan.new)} will be queued.` : 'No video is left to queue.'}</p>
      {#if leftOut.length}
        <p>Left out:</p>
        <ul class="list-disc pl-5">
          {#each leftOut as line (line)}<li>{line}</li>{/each}
        </ul>
      {/if}
      {#if plan.unmeasured}
        <p class="text-warn-text">
          {plan.unmeasured} of them {plan.unmeasured === 1 ? 'has' : 'have'} not been measured yet and
          may be HD already.
        </p>
      {/if}
    </div>
  {:else}
    <p class="text-body text-fg-2" role="status">Counting the videos</p>
  {/if}
  <div class="mt-4 flex justify-end gap-2">
    <button type="button" class="btn" onclick={oncancel}>
      {plan?.new === 0 ? 'Close' : 'Cancel'}
    </button>
    {#if plan?.new && !error}
      <button type="button" class="btn" onclick={onconfirm}>Queue {videos(plan.new)}</button>
    {/if}
  </div>
</Modal>
