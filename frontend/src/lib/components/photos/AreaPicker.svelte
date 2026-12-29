<!-- A frame over a photo: drag it, press where it should go, or move it with the arrow keys. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import type { Point } from '#lib/photoArea.js';
  import type { Area } from '#lib/api/types.js';
  import type { Size } from '#lib/viewer/size.js';

  let {
    src,
    photo,
    area,
    onmove,
  }: {
    /** The whole photo, of any size. */
    src: string | null;
    photo: Size;
    area: Area;
    onmove: (centre: Point) => void;
  } = $props();

  const STEPS: Record<string, [number, number]> = {
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
  };
  const whole = $derived(area.w === photo.width && area.h === photo.height);
  let box: HTMLElement;
  /** Where in the frame it is held, so that it does not jump under the finger. */
  let held: Point | null = null;

  const at = (e: PointerEvent): Point => {
    const { left, top, width, height } = box.getBoundingClientRect();
    return { x: (e.clientX - left) / width, y: (e.clientY - top) / height };
  };
  const centre = $derived<Point>({
    x: (area.x + area.w / 2) / photo.width,
    y: (area.y + area.h / 2) / photo.height,
  });

  function grab(e: PointerEvent) {
    const point = at(e);
    held = { x: point.x - centre.x, y: point.y - centre.y };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    e.stopPropagation();
  }

  function drag(e: PointerEvent) {
    if (!held) return;
    const point = at(e);
    onmove({ x: point.x - held.x, y: point.y - held.y });
  }

  function onkeydown(e: KeyboardEvent) {
    const step = STEPS[e.key];
    if (!step) return;
    e.preventDefault();
    onmove({
      x: centre.x + (step[0] * area.w) / 8 / photo.width,
      y: centre.y + (step[1] * area.h) / 8 / photo.height,
    });
  }
</script>

<!-- A press beside the frame is a shortcut for the mouse; the keyboard moves the frame itself. -->
<div
  bind:this={box}
  role="presentation"
  class="relative mx-auto max-h-[60dvh] max-w-full overflow-hidden rounded-control bg-black select-none"
  style:aspect-ratio="{photo.width} / {photo.height}"
  onpointerdown={(e) => onmove(at(e))}
>
  {#if src}
    <img {src} alt="" draggable="false" class="size-full object-fill" />
  {:else}
    <span class="flex size-full items-center justify-center">
      <Icon name="image" size={32} class="text-fg-3" />
    </span>
  {/if}
  {#if !whole}
    <button
      type="button"
      aria-label="Part to show: {area.x}, {area.y}. The arrow keys move it."
      class="absolute cursor-move touch-none border-2 border-accent shadow-[0_0_0_100vmax_rgb(0_0_0/0.55)]"
      style:left="{(area.x / photo.width) * 100}%"
      style:top="{(area.y / photo.height) * 100}%"
      style:width="{(area.w / photo.width) * 100}%"
      style:height="{(area.h / photo.height) * 100}%"
      onpointerdown={grab}
      onpointermove={drag}
      onpointerup={() => (held = null)}
      onpointercancel={() => (held = null)}
      {onkeydown}
    ></button>
  {/if}
</div>
<p class="text-meta text-fg-3">
  {whole
    ? 'The whole photo is shown.'
    : `Shows ${area.w} x ${area.h} pixels at true size. Drag the frame to what matters.`}
</p>
