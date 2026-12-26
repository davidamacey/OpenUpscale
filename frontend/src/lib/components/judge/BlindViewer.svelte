<!--
  Every output of one clip, played from one transport. The videos stay mounted when the layout or the
  shown output changes, so nothing restarts. Outputs are known here by label only.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import Icon from '../ui/Icon.svelte';
  import VideoPane from './VideoPane.svelte';
  import ViewerControls from './ViewerControls.svelte';
  import { DEFAULT_FPS, detectFps } from '#lib/viewer/frames.js';
  import { commandFor, type Command } from '#lib/viewer/keys.js';
  import { Transport } from '#lib/viewer/transport.js';
  import { FIT, panBy, zoomAt, zoomTransform } from '#lib/viewer/zoom.js';
  import type { Output } from '#lib/api/types.js';

  let { outputs }: { outputs: Output[] } = $props();

  const videos: Record<string, HTMLVideoElement> = {};
  let broken = $state<Record<string, boolean>>({});
  let ratio = $state(16 / 9);
  let shown = $state(0);
  let sideBySide = $state(false);
  let zoom = $state(FIT);
  let fpsChoice = $state(0);
  let detected = $state<number | null>(null);
  let now = $state({ time: 0, duration: 0, playing: false });
  let loop = $state(true);
  let muted = $state(false);

  const playable = () =>
    outputs.filter((o) => videos[o.id] && !broken[o.id]).map((o) => videos[o.id]);
  const transport = new Transport(playable);

  function refresh() {
    transport.fps = fpsChoice || detected || DEFAULT_FPS;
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
    // https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement/requestVideoFrameCallback
    const master = playable()[0];
    let times: number[] = [];
    let handle = 0;
    const sample: Parameters<HTMLVideoElement['requestVideoFrameCallback']>[0] = (_, meta) => {
      times = [...times.slice(-59), meta.mediaTime];
      detected = detectFps(times) ?? detected;
      handle = master.requestVideoFrameCallback(sample);
    };
    if (master && 'requestVideoFrameCallback' in master) {
      handle = master.requestVideoFrameCallback(sample);
    }
    return () => {
      cancelAnimationFrame(frame);
      if (handle) master.cancelVideoFrameCallback(handle);
    };
  });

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
        sideBySide = !sideBySide;
        break;
      case 'show':
        shown = command.index;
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

  function onkeydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector('dialog:modal')) return;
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

<section class="surface space-y-3 p-3" aria-label="Blind viewer">
  <div class="flex flex-wrap items-center gap-2">
    <div role="group" aria-label="Output shown" class="flex flex-wrap gap-1">
      {#each outputs as output, i (output.id)}
        <button
          type="button"
          class="btn-sm {i === shown ? 'btn-primary' : ''}"
          aria-pressed={i === shown}
          onclick={() => run({ do: 'show', index: i })}
        >
          <kbd>{i + 1}</kbd>
          {output.label}
        </button>
      {/each}
    </div>
    <button
      type="button"
      class="btn-sm ml-auto"
      aria-pressed={sideBySide}
      onclick={() => run({ do: 'layout' })}
    >
      <Icon name="columns-2" size={14} />
      {sideBySide ? 'One at a time' : 'Side by side'}
    </button>
  </div>

  <!-- One grid cell for all in flip mode, so switching is only a change of opacity. -->
  <div
    class="mx-auto grid gap-2 {sideBySide
      ? outputs.length > 2
        ? 'lg:grid-cols-2 2xl:grid-cols-3'
        : 'lg:grid-cols-2'
      : ''}"
    style:max-width={sideBySide ? undefined : `calc(70dvh * ${ratio})`}
  >
    {#each outputs as output, i (output.id)}
      <VideoPane
        {output}
        {ratio}
        stacked={!sideBySide}
        active={i === shown}
        transform={zoomTransform(zoom)}
        failed={broken[output.id] ?? false}
        onvideo={(video) => (videos[output.id] = video)}
        onratio={(value) => (ratio = value)}
        onerror={() => (broken[output.id] = true)}
        onzoom={(factor, x, y) => (zoom = zoomAt(zoom, factor, x, y))}
        onpan={(dx, dy) => (zoom = panBy(zoom, dx, dy))}
      />
    {/each}
  </div>

  <ViewerControls
    {...now}
    {loop}
    {muted}
    scale={zoom.scale}
    {detected}
    bind:fps={fpsChoice}
    {run}
    onseek={(time) => {
      transport.seek(time);
      refresh();
    }}
    onmute={() => (muted = !muted)}
  />
</section>
