<script lang="ts">
  import { untrack } from 'svelte';
  import type { Output } from '#lib/api/types.js';

  let {
    output,
    ratio,
    stacked,
    active,
    transform,
    failed,
    onvideo,
    onratio,
    onerror,
    onzoom,
    onpan,
  }: {
    output: Output;
    ratio: number;
    stacked: boolean;
    active: boolean;
    transform: string;
    failed: boolean;
    onvideo: (video: HTMLVideoElement) => void;
    onratio: (ratio: number) => void;
    onerror: () => void;
    onzoom: (factor: number, x: number, y: number) => void;
    onpan: (dx: number, dy: number) => void;
  } = $props();

  let last: { x: number; y: number } | null = null;

  // Wheel needs a non-passive listener, to stop the page scrolling under the pointer.
  function gestures(node: HTMLElement) {
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const box = node.getBoundingClientRect();
      onzoom(
        Math.exp(-e.deltaY * 0.002),
        (e.clientX - box.left) / box.width,
        (e.clientY - box.top) / box.height
      );
    };
    node.addEventListener('wheel', wheel, { passive: false });
    return () => node.removeEventListener('wheel', wheel);
  }

  function register(node: HTMLVideoElement) {
    untrack(() => onvideo(node));
  }

  function onpointermove(e: PointerEvent) {
    if (!last) return;
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect();
    onpan((e.clientX - last.x) / box.width, (e.clientY - last.y) / box.height);
    last = { x: e.clientX, y: e.clientY };
  }
</script>

<figure
  class="m-0 min-w-0 {stacked ? 'col-start-1 row-start-1' : ''} {stacked && !active
    ? 'pointer-events-none opacity-0'
    : ''}"
  aria-hidden={stacked && !active}
>
  <div
    {@attach gestures}
    role="presentation"
    class="relative cursor-grab touch-none overflow-hidden rounded-control border bg-black select-none {!stacked &&
    active
      ? 'border-accent'
      : 'border-line'}"
    style:aspect-ratio={ratio}
    onpointerdown={(e) => {
      last = { x: e.clientX, y: e.clientY };
      e.currentTarget.setPointerCapture(e.pointerId);
    }}
    {onpointermove}
    onpointerup={() => (last = null)}
    onpointercancel={() => (last = null)}
  >
    {#if output.video_url && !failed}
      <!-- Starts muted; the transport unmutes the first one. -->
      <video
        {@attach register}
        src={output.video_url}
        preload="auto"
        muted
        playsinline
        disablepictureinpicture
        class="pointer-events-none absolute inset-0 size-full origin-top-left object-contain"
        style:transform
        onloadedmetadata={(e) => {
          const { videoWidth, videoHeight } = e.currentTarget;
          if (videoWidth && videoHeight) onratio(videoWidth / videoHeight);
        }}
        {onerror}
      ></video>
    {:else}
      <p class="absolute inset-0 flex items-center justify-center text-body text-fg-2">
        {failed ? 'This video could not be played' : 'No video for this output'}
      </p>
    {/if}
    <span class="chip absolute top-2 left-2 bg-surface-3">{output.label}</span>
  </div>
</figure>
