<!-- How far one batch is, and what can be done with it now. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import { batchCounts, progressText } from '#lib/jobs.js';
  import type { Batch, JobSummary, Media } from '#lib/api/types.js';

  let {
    batch,
    media,
    running,
    oncancel,
  }: {
    batch: Batch;
    media: Media;
    /** The job of it that runs now. */
    running: JobSummary | undefined;
    oncancel: () => void;
  } = $props();

  const left = $derived(batch.queued + batch.running);
  const total = $derived(left + batch.done + batch.failed + batch.cancelled);
</script>

<div class="space-y-1.5">
  <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
    <p class="mr-auto min-w-0 text-body font-semibold break-all">{batch.label}</p>
    <p class="text-body text-fg-2">{batchCounts(batch, total)}</p>
    {#if left}
      <button type="button" class="btn-sm" onclick={oncancel}>Cancel the rest</button>
    {:else}
      <a
        class="btn-sm btn-primary"
        href={resolve(media === 'photo' ? '/photos?view=results' : '/videos?view=results')}
      >
        See the results
      </a>
    {/if}
  </div>
  <progress class="progress" aria-label={batch.label} max={total} value={total - left}></progress>
  {#if running?.progress}
    <p class="text-meta break-words text-fg-2">
      {running.source.split('/').at(-1)}: {progressText(running, running.progress)}
    </p>
  {/if}
</div>
