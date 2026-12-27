<!--
  Every output of one clip, played from one transport, for a blind round and for a preview. The videos stay
  mounted when the layout or the shown output changes, so nothing restarts. Outputs are known here by label
  only. The original is beside them to compare with; it is no output and is not scored.
-->
<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import VideoPane from './VideoPane.svelte';
  import ViewerControls from './ViewerControls.svelte';
  import { rangeFill } from '#lib/actions/rangeFill.js';
  import { dialogOpen } from '#lib/dialogs.js';
  import { DEFAULT_FPS } from '#lib/viewer/frames.js';
  import { commandFor, type Command } from '#lib/viewer/keys.js';
  import { Transport } from '#lib/viewer/transport.js';
  import { FIT, panBy, zoomAt, zoomTransform } from '#lib/viewer/zoom.js';
  import type { Clip, Output } from '#lib/api/types.js';

  type Layout = 'one' | 'side' | 'wipe';
  type Viewed = Pick<Clip, 'id' | 'frame_rate' | 'original'> & {
    outputs: Pick<Output, 'id' | 'label' | 'video_url'>[];
  };

  let {
    label,
    clip,
    broken = $bindable(),
    start = {},
  }: {
    label: string;
    clip: Viewed;
    /** By output ID, and by clip ID for the original: the video could not be played. */
    broken: Record<string, boolean>;
    /** How it opens: by default the first output alone, and a wipe from the original. */
    start?: { shown?: number; layout?: Layout; against?: string };
  } = $props();

  const id = $props.id();
  const LAYOUTS = [
    ['one', 'One at a time', 'square'],
    ['side', 'Side by side', 'columns-2'],
    ['wipe', 'Wipe', 'square-split-horizontal'],
  ] as const;

  const outputs = $derived(clip.outputs);
  const original = $derived(clip.original.video_url);
  const videos: Record<string, HTMLVideoElement> = {};
  let ratio = $state(16 / 9);
  let shown = $state(untrack(() => start.shown ?? 0));
  let layout = $state<Layout>(untrack(() => start.layout ?? 'one'));
  /** With one at a time: the original instead of the output. */
  let onOriginal = $state(false);
  /** The ID of what a wipe starts from, on the left: the original, or another output. */
  let against = $state(untrack(() => start.against ?? clip.id));
  /** Where a wipe changes to the output. */
  let split = $state(0.5);
  let truePixels = $state(false);
  let zoom = $state(FIT);
  let now = $state({ time: 0, duration: 0, playing: false });
  let loop = $state(true);
  let muted = $state(false);

  // The original last: the first one is heard and sets the time.
  const playable = () =>
    [...outputs.map((o) => o.id), clip.id]
      .filter((id) => videos[id] && !broken[id])
      .map((id) => videos[id]);
  const transport = new Transport(playable);
  /** What the wipe can start from. The output itself is never on both sides. */
  const lefts = $derived([
    ...(original ? [{ id: clip.id, label: 'Original' }] : []),
    ...outputs.filter((_, i) => i !== shown),
  ]);
  const left = $derived(lefts.find((one) => one.id === against)?.id ?? lefts[0]?.id);
  const partOf = (one: string, isShown: boolean) => {
    if (layout !== 'wipe') return undefined;
    if (one === left) return { from: 0, to: split };
    return isShown ? { from: split, to: 1 } : undefined;
  };
  const alone = $derived(layout === 'one' && onOriginal && !!original);
  const fps = $derived(clip.frame_rate || DEFAULT_FPS);

  function refresh() {
    transport.fps = fps;
    transport.loop = loop;
    transport.muted = muted;
    transport.tick();
    now = { time: transport.time, duration: transport.duration, playing: transport.playing };
  }

  onMount(() => {
    let frame = requestAnimationFrame(function step() {
      refresh();
      frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  });

  function loaded() {
    // One that was loaded again joins the others where they are.
    if (!transport.playing && transport.time) transport.seek(transport.time);
  }

  /** A click leaves the focus on its button, where Space would press that button again. */
  function keepFocus(node: HTMLElement) {
    const back = (e: MouseEvent) => {
      // `detail` is 0 for a button pressed from the keyboard, which keeps its focus.
      if (e.detail && (e.target as HTMLElement).closest('button')) {
        node.focus({ preventScroll: true });
      }
    };
    node.addEventListener('click', back);
    return () => node.removeEventListener('click', back);
  }

  function run(command: Command) {
    switch (command.do) {
      case 'toggle':
        refresh();
        transport.toggle();
        break;
      case 'loop':
        loop = !loop;
        break;
      case 'layout':
        layout = layout === command.layout ? 'one' : command.layout;
        break;
      case 'original':
        if (original) onOriginal = !onOriginal;
        break;
      case 'true-pixels':
        truePixels = !truePixels;
        break;
      case 'show':
        shown = command.index;
        onOriginal = false;
        break;
      case 'step':
        transport.step(command.frames);
        break;
      case 'skip':
        transport.seek(transport.time + command.seconds);
        break;
      case 'zoom':
        zoom = zoomAt(zoom, command.factor);
        break;
      case 'fit':
        zoom = FIT;
    }
    refresh();
  }

  function wipe(e: PointerEvent) {
    const handle = e.currentTarget as HTMLElement;
    if (e.type === 'pointerdown') handle.setPointerCapture(e.pointerId);
    if (!handle.hasPointerCapture(e.pointerId)) return;
    const box = handle.parentElement!.getBoundingClientRect();
    split = Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1);
  }

  function onkeydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey || dialogOpen()) return;
    const target = e.target as HTMLElement;
    if (target.closest('textarea, select, input:not([type=range], [type=checkbox], [type=radio])'))
      return;
    if (e.key === ' ' && target.closest('button, a, input, summary')) return;
    if (e.key.startsWith('Arrow') && target.closest('input')) return;
    const command = commandFor(e.key, outputs.length);
    if (!command) return;
    e.preventDefault();
    run(command);
  }
</script>

<svelte:window {onkeydown} />

<section
  {@attach keepFocus}
  class="surface space-y-3 p-3 outline-none"
  aria-label={label}
  tabindex="-1"
>
  <div class="flex flex-wrap items-center gap-2">
    <div role="group" aria-label="Output shown" class="flex flex-wrap gap-1">
      {#each outputs as output, i (output.id)}
        <button
          type="button"
          class="btn-sm {i === shown && !alone ? 'btn-primary' : ''}"
          aria-pressed={i === shown && !alone}
          onclick={() => run({ do: 'show', index: i })}
        >
          <kbd>{i + 1}</kbd>
          {output.label}
        </button>
      {/each}
      {#if original}
        <button
          type="button"
          class="btn-sm {alone ? 'btn-primary' : ''}"
          aria-pressed={alone}
          disabled={layout !== 'one'}
          onclick={() => run({ do: 'original' })}
        >
          <kbd>o</kbd>
          Original
        </button>
      {/if}
    </div>
    {#if original}
      <label class="flex items-center gap-2 text-body">
        <input type="checkbox" bind:checked={truePixels} />
        Original in its own size
      </label>
    {/if}
    <div role="group" aria-label="Layout" class="ml-auto flex flex-wrap gap-1">
      {#each LAYOUTS as [name, label, icon] (name)}
        {#if name !== 'wipe' || original}
          <button
            type="button"
            class="btn-sm {layout === name ? 'btn-primary' : ''}"
            aria-pressed={layout === name}
            onclick={() => (layout = name)}
          >
            <Icon name={icon} size={14} />
            {label}
          </button>
        {/if}
      {/each}
    </div>
  </div>

  <!-- One grid cell for all in flip mode, so switching is only a change of opacity. -->
  <div
    class="mx-auto grid gap-2 {layout === 'side'
      ? outputs.length + (original ? 1 : 0) > 2
        ? 'lg:grid-cols-2 2xl:grid-cols-3'
        : 'lg:grid-cols-2'
      : ''}"
    style:max-width={layout === 'side' ? undefined : `calc(70dvh * ${ratio})`}
  >
    {#if original}
      <VideoPane
        label="Original"
        url={original}
        {ratio}
        stacked={layout !== 'side'}
        active={(layout === 'wipe' && left === clip.id) || alone}
        clip={partOf(clip.id, false)}
        {truePixels}
        showSize
        transform={zoomTransform(zoom)}
        zoomed={zoom.scale > 1}
        failed={broken[clip.id] ?? false}
        onvideo={(video) => (videos[clip.id] = video)}
        onloaded={loaded}
        onerror={() => (broken[clip.id] = true)}
        onretry={() => (broken[clip.id] = false)}
        onzoom={(factor, x, y) => (zoom = zoomAt(zoom, factor, x, y))}
        onpan={(dx, dy) => (zoom = panBy(zoom, dx, dy))}
      />
    {/if}
    {#each outputs as output, i (output.id)}
      <VideoPane
        label={output.label}
        url={output.video_url}
        {ratio}
        stacked={layout !== 'side'}
        active={(i === shown && !alone) || (layout === 'wipe' && left === output.id)}
        clip={partOf(output.id, i === shown)}
        transform={zoomTransform(zoom)}
        zoomed={zoom.scale > 1}
        failed={broken[output.id] ?? false}
        onvideo={(video) => (videos[output.id] = video)}
        onloaded={(shape) => {
          if (shape) ratio = shape;
          loaded();
        }}
        onerror={() => (broken[output.id] = true)}
        onretry={() => (broken[output.id] = false)}
        onzoom={(factor, x, y) => (zoom = zoomAt(zoom, factor, x, y))}
        onpan={(dx, dy) => (zoom = panBy(zoom, dx, dy))}
      />
    {/each}
    {#if layout === 'wipe'}
      <div class="pointer-events-none relative z-10 col-start-1 row-start-1">
        <div
          role="presentation"
          class="pointer-events-auto absolute inset-y-0 flex w-8 -translate-x-1/2 cursor-ew-resize touch-none justify-center"
          style:left="{split * 100}%"
          onpointerdown={wipe}
          onpointermove={wipe}
        >
          <span class="h-full w-0.5 bg-accent"></span>
        </div>
      </div>
    {/if}
  </div>
  {#if layout === 'wipe'}
    <div class="flex flex-wrap items-center gap-3 text-body text-fg-2">
      <label class="sr-only" for="{id}-left">Compare with</label>
      <select
        id="{id}-left"
        class="select w-auto max-w-full"
        bind:value={() => left, (chosen) => (against = chosen ?? clip.id)}
      >
        {#each lefts as one (one.id)}<option value={one.id}>{one.label}</option>{/each}
      </select>
      <input
        type="range"
        class="range min-w-40 flex-1"
        aria-label="Wipe position"
        min="0"
        max="1"
        step="0.01"
        bind:value={split}
        {@attach rangeFill(split)}
      />
      {outputs[shown].label}
    </div>
  {/if}

  <ViewerControls
    {...now}
    {loop}
    {muted}
    scale={zoom.scale}
    {fps}
    {run}
    onseek={(time) => {
      transport.seek(time);
      refresh();
    }}
    onmute={() => (muted = !muted)}
  />
</section>
