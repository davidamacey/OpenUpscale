<!-- What the choice would take, asked for again after each change, and the button that queues it. -->
<script lang="ts">
  import ErrorState from '../ui/ErrorState.svelte';
  import Icon from '../ui/Icon.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatBytes, formatDuration, formatRange } from '#lib/format.js';
  import { photos, photosLeftOut } from '#lib/jobs.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { PhotoJobsRequest, PhotoPlan, QueuedPhotos } from '#lib/api/types.js';

  let {
    request,
    installed,
    onqueued,
  }: {
    request: PhotoJobsRequest;
    installed: boolean;
    onqueued: (queued: QueuedPhotos) => void;
  } = $props();

  const PAUSE_MS = 300;
  let plan = $state.raw<PhotoPlan | null>(null);
  let counting = $state(true);
  let error = $state('');
  let busy = $state(false);
  let asked = $state(0);
  const leftOut = $derived(plan ? photosLeftOut(plan) : []);

  $effect(() => {
    const body = request;
    void asked;
    let current = true;
    counting = true;
    const timer = setTimeout(async () => {
      try {
        const answer = await api.planPhotos(body);
        if (!current) return;
        plan = answer;
        error = '';
      } catch (err) {
        if (current) error = errorText(err);
      } finally {
        if (current) counting = false;
      }
    }, PAUSE_MS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  });

  async function queue() {
    busy = true;
    try {
      const queued = await api.queuePhotos(request);
      toast.success(
        [`Queued ${photos(queued.batch?.queued ?? 0)}`, ...photosLeftOut(queued)].join('. ')
      );
      onqueued(queued);
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

{#if error}
  <ErrorState message={error} onretry={() => (asked += 1)} />
{:else if plan}
  <div class="space-y-1 text-body text-fg-2">
    {#if plan.new}
      <p>
        {#if plan.time_s}About {formatRange(plan.time_s, formatDuration)}{:else}The time is known
          once a photo has finished{/if}{#if plan.size_bytes}, and {formatRange(
            plan.size_bytes,
            formatBytes
          )} on the disk{/if}.
      </p>
      {#if plan.unread}
        <p class="text-meta">
          {plan.unread} of them {plan.unread === 1 ? 'was' : 'were'} not opened yet, and may be refused
          when {plan.unread === 1 ? 'its turn comes' : 'their turn comes'}.
        </p>
      {/if}
    {:else}
      <p>No photo is left to upscale.</p>
    {/if}
    {#if leftOut.length}
      <ul class="list-disc pl-5 text-meta text-warn-text">
        {#each leftOut as line (line)}<li>{line}</li>{/each}
      </ul>
    {/if}
    {#if plan.refusals.length}
      <details open={plan.refusals.length < 4}>
        <summary class="cursor-pointer py-1 text-meta">Why they cannot be taken</summary>
        <dl class="max-h-40 space-y-1 overflow-y-auto text-meta">
          {#each plan.refusals as { path, reason } (path)}
            <div>
              <dt class="break-all text-fg-1">{path}</dt>
              <dd class="break-words">{reason}</dd>
            </div>
          {/each}
        </dl>
      </details>
    {/if}
  </div>
{/if}
<button
  type="button"
  class="btn btn-primary w-full"
  disabled={!installed || !plan?.new || counting || busy || !!error}
  onclick={queue}
>
  <Icon name="list" />
  {plan?.new && !error
    ? `Upscale ${photos(plan.new)}`
    : counting && installed
      ? 'Counting the photos'
      : 'Upscale'}
</button>
