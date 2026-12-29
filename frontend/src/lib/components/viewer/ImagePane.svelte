<script lang="ts">
  import Pane from './Pane.svelte';
  import { PictureTries } from '#lib/pictureTries.svelte.js';
  import { sizeOf, type Size } from '#lib/viewer/size.js';
  import type { PaneProps } from './pane';

  let { onloaded, onerror, ...pane }: PaneProps = $props();

  const tries = new PictureTries();
  let size = $state<Size | null>(null);
</script>

<Pane
  {...pane}
  {size}
  words={{ failed: 'This picture could not be shown', missing: 'No picture for this output' }}
>
  {#snippet media(url, fit)}
    {#if tries.failed === url}
      <p class="text-body text-fg-2" role="status">The picture is being made</p>
    {:else}
      <img
        src={url}
        alt={pane.label}
        draggable="false"
        class={fit.class}
        style:width={fit.width}
        style:height={fit.height}
        onload={(e) => {
          const image = e.currentTarget as HTMLImageElement;
          size = sizeOf(image.naturalWidth, image.naturalHeight);
          onloaded(size);
        }}
        onerror={() => tries.failedToLoad(url, onerror)}
      />
    {/if}
  {/snippet}
</Pane>
