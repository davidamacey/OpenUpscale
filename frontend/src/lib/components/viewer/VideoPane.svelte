<script lang="ts">
  import { untrack } from 'svelte';

  let {
    label,
    url,
    ratio,
    stacked,
    active,
    transform,
    zoomed,
    failed,
    clip,
    truePixels = false,
    showSize = false,
    onvideo,
    onloaded,
    onerror,
    onretry,
    onzoom,
    onpan,
  }: {
    label: string;
    url: string | null;
    ratio: number;
    stacked: boolean;
    active: boolean;
    transform: string;
    zoomed: boolean;
    failed: boolean;
    /** The part of the pane, as fractions of its width, that a wipe leaves to this one. */
    clip?: { from: number; to: number };
    /** One pixel of the video on one of the screen, instead of filling the pane. */
    truePixels?: boolean;
    showSize?: boolean;
    onvideo: (video: HTMLVideoElement) => void;
    /** With the picture's width over its height, when it has a picture. */
    onloaded: (ratio: number | null) => void;
    onerror: () => void;
    onretry: () => void;
    onzoom: (factor: number, x: number, y: number) => void;
    onpan: (dx: number, dy: number) => void;
  } = $props();

  let size = $state<{ width: number; height: number } | null>(null);
  let screenScale = $state(1);
  const own = $derived(truePixels && size ? size : null);
  // On the right, a wipe would hide it on the left.
  const labelled = $derived(clip && clip.from > 0 ? 'right-2' : 'left-2');

  let last: { x: number; y: number } | null = null;

  // Zooms with Ctrl only, which a trackpad pinch also sends: a plain wheel scrolls the page. The
  // listener is not passive, so that it can keep the browser from zooming the page instead.
  function gestures(node: HTMLElement) {
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const box = node.getBoundingClientRect();
      onzoom(
        // A wheel moves about 100 at a time, a pinch only a few.
        Math.exp(-Math.min(Math.max(e.deltaY, -50), 50) * 0.01),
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

<svelte:window bind:devicePixelRatio={screenScale} />

<figure
  class="m-0 min-w-0 {stacked ? 'col-start-1 row-start-1' : ''} {stacked && !active
    ? 'pointer-events-none opacity-0'
    : ''}"
  aria-hidden={stacked && !active}
  style:clip-path={clip ? `inset(0 ${(1 - clip.to) * 100}% 0 ${clip.from * 100}%)` : undefined}
>
  <div
    {@attach gestures}
    role="presentation"
    class="relative {zoomed
      ? 'cursor-grab touch-none'
      : 'touch-pan-y touch-pinch-zoom'} overflow-hidden rounded-control border bg-black select-none {!stacked &&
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
    {#if url && !failed}
      <div
        class="pointer-events-none absolute inset-0 flex origin-top-left items-center justify-center"
        style:transform
      >
        <!-- Starts muted; the transport unmutes the first one. -->
        <video
          {@attach register}
          src={url}
          preload="auto"
          muted
          playsinline
          disablepictureinpicture
          class={own ? 'max-w-none shrink-0' : 'size-full object-contain'}
          style:width={own ? `${own.width / screenScale}px` : undefined}
          style:height={own ? `${own.height / screenScale}px` : undefined}
          onloadedmetadata={(e) => {
            const { videoWidth: width, videoHeight: height } = e.currentTarget;
            size = width && height ? { width, height } : null;
            onloaded(size && width / height);
          }}
          {onerror}
        ></video>
      </div>
    {:else}
      <div
        class="absolute inset-0 flex flex-col items-center justify-center gap-2 text-body text-fg-2"
      >
        <p>{failed ? 'This video could not be played' : 'No video for this output'}</p>
        {#if failed}
          <button
            type="button"
            class="btn"
            onpointerdown={(e) => e.stopPropagation()}
            onclick={onretry}
          >
            Load {label} again
          </button>
        {/if}
      </div>
    {/if}
    <span class="chip absolute top-2 {labelled} bg-surface-3">
      {label}{showSize && size ? ` ${size.width} x ${size.height}` : ''}
    </span>
  </div>
</figure>
