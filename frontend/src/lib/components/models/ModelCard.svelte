<!-- One model: what it is for, its terms, the state of its file, and what can be done with it. -->
<script lang="ts">
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import Icon from '../ui/Icon.svelte';
  import { labelOf } from '#lib/choices.js';
  import { formatBytes } from '#lib/format.js';
  import { isMoving, STATES, stateText, photoKinds, usedFor } from '#lib/models.js';
  import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
  import type { Engine, Preset, SourceKind } from '#lib/api/types.js';

  let {
    engine,
    presets,
    busy,
    ondownload,
    onverify,
    onremove,
  }: {
    engine: Engine;
    presets: Preset[];
    busy: boolean;
    ondownload: () => void;
    onverify: () => void;
    onremove: () => void;
  } = $props();

  const id = $props.id();
  const COST = {
    light: 'Light work',
    medium: 'Medium work',
    heavy: 'Heavy work',
    extreme: 'Very slow',
  };
  const uses = $derived(usedFor(engine, presets));
  const names = (kinds: SourceKind[]) =>
    kinds.map((kind) => labelOf(optionsStore.all.source_kinds, kind));
  const suggested = $derived([
    ...names(uses.suggested),
    ...photoKinds(engine, photoOptionsStore.data),
  ]);
  const size = $derived(formatBytes(engine.size_bytes));
  let removing = $state(false);
</script>

<article class="surface flex flex-col gap-2 p-4" aria-labelledby={id}>
  <div class="flex items-start justify-between gap-2">
    <h3 {id} class="text-title font-semibold">{engine.name}</h3>
    <span class="chip {STATES[engine.state].chip}" role="status">{stateText(engine)}</span>
  </div>
  {#if engine.state === 'downloading'}
    <progress
      class="progress"
      aria-label="Download of {engine.name}"
      max={engine.size_bytes}
      value={engine.bytes_done}
    ></progress>
  {/if}
  {#if engine.note}<p class="text-body break-words text-warn-text">{engine.note}</p>{/if}
  <dl class="space-y-1 text-body text-fg-2">
    <div>
      <dt class="text-meta text-fg-3">Good for</dt>
      <dd>{engine.good_for}</dd>
    </div>
    <div>
      <dt class="text-meta text-fg-3">Weak at</dt>
      <dd>{engine.weak_at}</dd>
    </div>
  </dl>
  <div class="flex flex-wrap gap-1">
    <span class="chip {engine.cost === 'extreme' ? 'chip-warn' : ''}">{COST[engine.cost]}</span>
    {#if engine.step === 'clean'}<span class="chip">Cleans first</span>{/if}
    {#if engine.scale > 1}<span class="chip">{engine.scale}x</span>{/if}
    {#if engine.needs_gb}
      <span class="chip">Needs {engine.needs_gb} GB of graphics memory</span>
    {/if}
    {#if engine.min_lines}<span class="chip">From {engine.min_lines} lines</span>{/if}
  </div>
  {#if uses.judged.length}
    <p class="text-meta text-success-text">
      Judged best by you for {names(uses.judged).join(', ')}
    </p>
  {/if}
  {#if suggested.length}
    <p class="text-meta text-fg-2">Suggested for {suggested.join(', ')}</p>
  {/if}
  <p class="text-meta text-fg-3">{engine.licence}</p>
  {#if engine.credit}<p class="text-meta break-words text-fg-3">{engine.credit}</p>{/if}
  <p class="flex gap-3 text-meta">
    <a class="underline" href={engine.page} target="_blank" rel="external noreferrer">
      About this model
    </a>
    {#if engine.licence_page}
      <a class="underline" href={engine.licence_page} target="_blank" rel="external noreferrer">
        Licence
      </a>
    {/if}
  </p>
  {#if !['built-in', 'unavailable'].includes(engine.state) && !isMoving(engine)}
    <div class="mt-auto flex flex-wrap gap-2 pt-1">
      {#if engine.state !== 'ready'}
        <button type="button" class="btn btn-primary" disabled={busy} onclick={ondownload}>
          <Icon name="download" /> Download {size}
        </button>
      {/if}
      {#if engine.state === 'ready' || engine.state === 'damaged'}
        <button type="button" class="btn" disabled={busy} onclick={onverify}>
          <Icon name="refresh-cw" /> Check
        </button>
      {/if}
      {#if engine.removable}
        <button type="button" class="btn" disabled={busy} onclick={() => (removing = true)}>
          <Icon name="trash-2" /> Remove
        </button>
      {/if}
    </div>
  {/if}
</article>

{#if removing}
  <ConfirmDialog
    title="Remove {engine.name}?"
    message="This frees {size} in the model store. You can download it again."
    confirmLabel="Remove"
    onconfirm={() => {
      removing = false;
      onremove();
    }}
    oncancel={() => (removing = false)}
  />
{/if}
