<script lang="ts">
  import EmptyState from '../ui/EmptyState.svelte';
  import Icon from '../ui/Icon.svelte';
  import { formatTime } from '#lib/format.js';
  import type { Round } from '#lib/api/types.js';

  let { round, oncancel }: { round: Round; oncancel: () => void } = $props();
</script>

{#if round.status === 'failed'}
  <EmptyState
    icon="triangle-alert"
    title="The round failed"
    description="{round.error ??
      'At least one render did not finish'}. Create it again once the cause is fixed."
  />
{:else if round.status === 'cancelled'}
  <EmptyState icon="x" title="The round was cancelled" />
{:else}
  <div class="mb-3 flex flex-wrap items-center gap-3">
    <p class="min-w-0 flex-1 text-body text-fg-2" role="status">
      Rendering. This page updates by itself, and the viewer opens when every output is ready.
    </p>
    <button type="button" class="btn" onclick={oncancel}><Icon name="x" /> Cancel</button>
  </div>
{/if}
<div class="surface mt-3 divide-y divide-line">
  {#each round.clips as clip (clip.id)}
    <div class="flex flex-wrap items-center gap-2 p-3">
      <span class="min-w-0 flex-1 text-body break-all">
        {clip.source}, from {formatTime(clip.start_s ?? 0)} for {clip.seconds} s
      </span>
      {#each clip.outputs as output (output.id)}
        <span
          class="chip {output.status === 'done'
            ? 'chip-success'
            : output.status === 'failed'
              ? 'chip-danger'
              : ''}"
        >
          {output.label}: {output.status}
        </span>
      {/each}
    </div>
  {/each}
</div>
