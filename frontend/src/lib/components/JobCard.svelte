<script lang="ts">
  import Icon from './ui/Icon.svelte';
  import LogView from './LogView.svelte';
  import { labelOf } from '#lib/choices.js';
  import { formatDate } from '#lib/format.js';
  import { isActive } from '#lib/jobs.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import type { Job } from '#lib/api/types.js';

  let { job, engine, oncancel }: { job: Job; engine: string; oncancel: () => void } = $props();

  const TONE = {
    queued: '',
    running: 'chip-warn',
    done: 'chip-success',
    failed: 'chip-danger',
    cancelled: '',
  };
  let open = $state(false);
</script>

<article class="surface space-y-2 p-3">
  <div class="flex flex-wrap items-center gap-2">
    <h2 class="min-w-0 flex-1 text-body font-semibold break-all">{job.source}</h2>
    {#if job.preset}<span class="chip">{job.preset}</span>{/if}
    <span class="chip">{engine}</span>
    <span class="chip">{job.height}p</span>
    {#if job.motion !== 'auto'}
      <span class="chip">{labelOf(optionsStore.all.motions, job.motion)}</span>
    {/if}
    <span class="chip">{job.output_settings.container}</span>
    <span class="chip {TONE[job.status]}">{job.status}</span>
    <span class="text-meta text-fg-3">{formatDate(job.created_at)}</span>
    {#if isActive(job)}
      <button type="button" class="btn-sm" onclick={oncancel}>
        <Icon name="x" size={14} /> Cancel
      </button>
    {/if}
  </div>
  {#if job.note}<p class="text-meta text-fg-2">{job.note}</p>{/if}
  {#if job.output}
    <p class="text-meta break-all text-fg-2">Output: <code>{job.output}</code></p>
  {/if}
  {#if job.log}
    <button
      type="button"
      class="btn-sm btn-ghost"
      aria-expanded={open}
      onclick={() => (open = !open)}
    >
      {open ? 'Hide log' : 'Show log'}
    </button>
    {#if open}<LogView text={job.log} />{/if}
  {/if}
</article>
