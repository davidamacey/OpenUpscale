<!-- What is made of a photo, in a few words. -->
<script lang="ts">
  import { labelOf } from '#lib/choices.js';
  import { photoOptionsStore } from '#lib/stores/options.svelte.js';
  import type { PhotoScale, PhotoSettings } from '#lib/api/types.js';

  let { scale, settings }: { scale: PhotoScale | null; settings: PhotoSettings | null } = $props();

  const options = $derived(photoOptionsStore.data);
</script>

{#if scale}<span class="chip">{scale}x</span>{/if}
{#if settings?.clean}
  <span class="chip">{labelOf(options?.cleans ?? [], settings.clean)}</span>
{/if}
{#if settings && settings.format !== 'same'}
  <span class="chip">{labelOf(options?.formats ?? [], settings.format)}</span>
{/if}
{#if settings && !settings.location}<span class="chip">Without the place</span>{/if}
