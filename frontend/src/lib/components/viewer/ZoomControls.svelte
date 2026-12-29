<script lang="ts">
  import type { Snippet } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import type { Command } from '#lib/viewer/keys.js';

  let {
    scale,
    run,
    children,
  }: { scale: number; run: (command: Command) => void; children?: Snippet } = $props();
</script>

<div class="ml-auto flex items-center gap-1">
  {@render children?.()}
  <button
    type="button"
    class="btn btn-icon"
    aria-label="Zoom out"
    onclick={() => run({ do: 'zoom', factor: 1 / 1.5 })}
  >
    <Icon name="zoom-out" />
  </button>
  <button type="button" class="btn" title="Fit" onclick={() => run({ do: 'fit' })}>
    {Math.round(scale * 100)}%
  </button>
  <button
    type="button"
    class="btn btn-icon"
    aria-label="Zoom in"
    onclick={() => run({ do: 'zoom', factor: 1.5 })}
  >
    <Icon name="zoom-in" />
  </button>
</div>
