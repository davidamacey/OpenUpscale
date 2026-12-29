<script lang="ts">
  import { untrack } from 'svelte';
  import Pane from './Pane.svelte';
  import { sizeOf, type Size } from '#lib/viewer/size.js';
  import type { PaneProps } from './pane';

  let { onvideo, onloaded, onerror, ...pane }: PaneProps = $props();

  let size = $state<Size | null>(null);

  function register(node: HTMLVideoElement) {
    untrack(() => onvideo?.(node));
  }
</script>

<Pane
  {...pane}
  {size}
  words={{ failed: 'This video could not be played', missing: 'No video for this output' }}
>
  {#snippet media(url, fit)}
    <!-- Starts muted; the transport unmutes the first one. -->
    <video
      {@attach register}
      src={url}
      preload="auto"
      muted
      playsinline
      disablepictureinpicture
      class={fit.class}
      style:width={fit.width}
      style:height={fit.height}
      onloadedmetadata={(e) => {
        size = sizeOf(e.currentTarget.videoWidth, e.currentTarget.videoHeight);
        onloaded(size);
      }}
      {onerror}
    ></video>
  {/snippet}
</Pane>
