<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { rangeFill } from '#lib/actions/rangeFill.js';
  import { formatTime } from '#lib/format.js';
  import { FRAME_RATES, frameIndex, DEFAULT_FPS } from '#lib/viewer/frames.js';
  import type { Command } from '#lib/viewer/keys.js';

  let {
    time,
    duration,
    playing,
    loop,
    muted,
    scale,
    detected,
    fps = $bindable(),
    run,
    onseek,
    onmute,
  }: {
    time: number;
    duration: number;
    playing: boolean;
    loop: boolean;
    muted: boolean;
    scale: number;
    detected: number | null;
    fps: number;
    run: (command: Command) => void;
    onseek: (time: number) => void;
    onmute: () => void;
  } = $props();

  const rate = (value: number) => Number(value.toFixed(3));
  const frame = $derived(frameIndex(time, fps || detected || DEFAULT_FPS));
</script>

<input
  type="range"
  class="range"
  aria-label="Position"
  min="0"
  max={duration || 1}
  step="0.01"
  value={time}
  disabled={!duration}
  oninput={(e) => onseek(Number(e.currentTarget.value))}
  {@attach rangeFill(time)}
/>
<div class="flex flex-wrap items-center gap-2">
  <button type="button" class="btn btn-primary" onclick={() => run({ do: 'toggle' })}>
    <Icon name={playing ? 'pause' : 'play'} />
    {playing ? 'Pause' : 'Play'}
  </button>
  <button
    type="button"
    class="btn btn-icon"
    aria-label="Back one frame"
    onclick={() => run({ do: 'step', frames: -1 })}
  >
    <Icon name="skip-back" />
  </button>
  <button
    type="button"
    class="btn btn-icon"
    aria-label="Forward one frame"
    onclick={() => run({ do: 'step', frames: 1 })}
  >
    <Icon name="skip-forward" />
  </button>
  <button
    type="button"
    class="btn {loop ? 'btn-primary' : ''}"
    aria-pressed={loop}
    onclick={() => run({ do: 'loop' })}
  >
    <Icon name="repeat" /> Loop
  </button>
  <button type="button" class="btn" aria-pressed={muted} onclick={onmute}>
    <Icon name="volume-2" />
    {muted ? 'Sound off' : 'Sound on'}
  </button>
  <span class="font-mono text-meta text-fg-2">
    {formatTime(time)} / {formatTime(duration)}, frame {frame}
  </span>
  <label class="flex items-center gap-1 text-meta text-fg-2">
    Frame rate
    <select class="select w-auto" bind:value={fps}>
      <option value={0}>Auto{detected ? ` (${rate(detected)})` : ''}</option>
      {#each FRAME_RATES as value (value)}
        <option {value}>{rate(value)}</option>
      {/each}
    </select>
  </label>
  <div class="ml-auto flex items-center gap-1">
    <button
      type="button"
      class="btn btn-icon"
      aria-label="Zoom out"
      onclick={() => run({ do: 'zoom', factor: 1 / 1.5 })}
    >
      <Icon name="zoom-out" />
    </button>
    <button type="button" class="btn" onclick={() => run({ do: 'fit' })}>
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
</div>
