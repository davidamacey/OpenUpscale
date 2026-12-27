<!-- Grid or list. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import type { MediaView } from '#lib/gallery.js';

  let { view, onchange }: { view: MediaView; onchange: (view: MediaView) => void } = $props();

  const CHOICES = [
    { view: 'grid', label: 'Grid view', icon: 'layout-grid' },
    { view: 'list', label: 'List view', icon: 'list' },
  ] as const;
</script>

<div class="flex gap-1" role="group" aria-label="View">
  {#each CHOICES as choice (choice.view)}
    <button
      type="button"
      class="btn-sm btn-icon"
      aria-label={choice.label}
      title={choice.label}
      aria-pressed={view === choice.view}
      onclick={() => onchange(choice.view)}
    >
      <Icon name={choice.icon} />
    </button>
  {/each}
</div>
