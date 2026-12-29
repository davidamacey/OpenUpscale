<!-- Queues one file, its season or show, or every video in a folder, for upscaling: say what it is, and press Queue. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import ClipForm from './ClipForm.svelte';
  import ConfirmQueue from './ConfirmQueue.svelte';
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import ChoiceSelect from '../ui/ChoiceSelect.svelte';
  import Icon from '../ui/Icon.svelte';
  import MissingModel from '../models/MissingModel.svelte';
  import Step from '../ui/Step.svelte';
  import OutputOptions from '../OutputOptions.svelte';
  import RenderOptions from '../RenderOptions.svelte';
  import PreviewForm from './PreviewForm.svelte';
  import CleanupOptions from './CleanupOptions.svelte';
  import SavePreset from './SavePreset.svelte';
  import SuggestSettings from './SuggestSettings.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { enlarging } from '#lib/kinds.js';
  import { queuedNote } from '#lib/jobs.js';
  import { rememberPreset, startPreset } from '#lib/lastPreset.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { systemStore } from '#lib/stores/system.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { defaultOf, labelsOf } from '#lib/choices.js';
  import type { Engine, JobRequest, OnExisting, Preset, Suggestion } from '#lib/api/types.js';

  let {
    root,
    path,
    folder = false,
    show = null,
    season = null,
    lines = null,
    duration = null,
    engines = $bindable(),
    preferred = null,
    presets = $bindable(),
    onqueued,
  }: {
    root: string;
    path: string;
    folder?: boolean;
    /** What the video belongs to, where the index knows it. */
    show?: string | null;
    season?: number | null;
    /** The height of the video, where it is known. */
    lines?: number | null;
    /** The length of the video in seconds; without it no preview is offered. */
    duration?: number | null;
    engines: Engine[];
    /** The preset of the preferences. */
    preferred?: string | null;
    presets: Preset[];
    onqueued?: () => void;
  } = $props();

  const id = $props.id();

  const draftOf = (preset: Preset) => ({
    engine: preset.uses,
    height: preset.height,
    motion: preset.motion,
    aspect: preset.aspect,
    cleanup: [...preset.cleanup],
    output_settings: { ...preset.output_settings },
  });
  type Draft = ReturnType<typeof draftOf>;

  const first = untrack(() => startPreset(presets, root, localStorage, preferred) ?? presets[0]);
  let presetId = $state(first.id);
  let draft = $state<Draft>(draftOf(first));
  let onExisting = $state<OnExisting>(defaultOf(optionsStore.all.on_existing));
  /** Only this graphics card may take it; null: any. */
  let card = $state<number | null>(null);
  let scope = $state<NonNullable<JobRequest['scope']>>('path');
  /** Its fields are like those of the preview, so they are there only when asked for. */
  let excerpting = $state(false);
  let neededOnly = $state(true);
  let busy = $state(false);
  let asking = $state<'' | 'queue' | 'save' | 'delete'>('');

  /** A folder, season or show can be a whole library: it is counted and confirmed first. */
  const many = $derived(folder || scope !== 'path');
  const seasonName = $derived(`${show}, season ${season}`);
  const name = $derived(
    scope === 'path'
      ? [root, path].filter(Boolean).join('/')
      : scope === 'season'
        ? seasonName
        : show
  );
  const what = $derived(
    folder
      ? `Every video in ${name}. You see how many before they are queued.`
      : many
        ? `${scope === 'show' ? 'All of ' : ''}${name}. You see how many before they are queued.`
        : 'This video, as a whole. It is written as a new file.'
  );
  const cards = $derived(systemStore.data?.gpus ?? []);
  const preset = $derived(presets.find((p) => p.id === presetId) ?? presets[0]);
  const engine = $derived(engines.find((e) => e.id === draft.engine));
  /** Only what differs from the preset. */
  const overrides = $derived.by(() => {
    const before = draftOf(preset);
    const found: NonNullable<JobRequest['overrides']> = {};
    if (draft.engine !== before.engine) found.engine = draft.engine;
    if (draft.height !== before.height) found.height = draft.height;
    if (draft.motion !== before.motion) found.motion = draft.motion;
    if (draft.aspect !== before.aspect) found.aspect = draft.aspect;
    if (draft.cleanup.join() !== before.cleanup.join()) {
      found.cleanup = $state.snapshot(draft.cleanup);
    }
    if (JSON.stringify(draft.output_settings) !== JSON.stringify(before.output_settings)) {
      found.output_settings = $state.snapshot(draft.output_settings);
    }
    return found;
  });
  const changed = $derived(Object.keys(overrides).length > 0);
  /** What will be made. The preset says it of itself; of one with changes the server is asked. */
  let changedSummary = $state('');
  $effect(() => {
    if (!changed) return;
    let stale = false;
    api.presetSummary(preset.id, $state.snapshot(overrides)).then(
      ({ summary }) => {
        if (!stale) changedSummary = summary;
      },
      (err: unknown) => toast.error(errorText(err))
    );
    return () => {
      stale = true;
      changedSummary = '';
    };
  });
  const own = $derived({
    // A model nobody picked goes on following what is judged best.
    engine: overrides.engine ?? preset.engine,
    height: draft.height,
    motion: draft.motion,
    aspect: draft.aspect,
    cleanup: $state.snapshot(draft.cleanup),
    output_settings: $state.snapshot(draft.output_settings),
  });

  function choose(next: Preset) {
    presetId = next.id;
    draft = draftOf(next);
    rememberPreset(localStorage, root, next.id);
  }

  function take(suggested: Suggestion) {
    const next = presets.find((p) => p.id === suggested.preset_id);
    if (!next) return;
    // For this video only: the next one of the folder starts as before.
    presetId = next.id;
    draft = { ...draftOf(next), cleanup: suggested.cleanup };
  }

  function submit(e: SubmitEvent) {
    e.preventDefault();
    if (many) asking = 'queue';
    else void queue();
  }

  async function attempt(work: () => Promise<string>) {
    asking = '';
    busy = true;
    try {
      toast.success(await work());
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  const request = $derived<JobRequest>({
    root,
    path,
    preset_id: preset.id,
    overrides,
    on_existing: onExisting,
    card,
    scope,
    needed_only: many && neededOnly,
  });

  const queue = () =>
    attempt(async () => {
      const note = queuedNote(await api.createJobs(request));
      onqueued?.();
      return note;
    });

  const update = () =>
    attempt(async () => {
      const { id, name, source_kind } = preset;
      if (!source_kind) throw new Error('a preset of your own has a kind of source');
      const saved = await api.updatePreset(id, { ...own, name, source_kind });
      presets = presets.map((p) => (p.id === id ? saved : p));
      choose(saved);
      return `Saved ${name}`;
    });

  const remove = () =>
    attempt(async () => {
      const { id, name } = preset;
      await api.deletePreset(id);
      const left = presets.filter((p) => p.id !== id);
      choose(startPreset(left, root, localStorage, preferred) ?? left[0]);
      presets = left;
      return `Deleted ${name}`;
    });

  function added(saved: Preset) {
    asking = '';
    presets = [...presets, saved];
    choose(saved);
    toast.success(`Saved ${saved.name}`);
  }
</script>

<Step number={2} title="Options">
  <form {id} class="space-y-2" onsubmit={submit}>
    {#if show && !folder}
      <label class="block text-meta text-fg-2">
        What to queue
        <select class="select mt-1 w-full" bind:value={scope}>
          <option value="path">This video</option>
          {#if season !== null}<option value="season">{seasonName}</option>{/if}
          <option value="show">All of {show}</option>
        </select>
      </label>
    {/if}
    {#if many}
      <label class="flex items-start gap-2 text-body">
        <input type="checkbox" class="mt-1" bind:checked={neededOnly} />
        Only videos that are not HD yet and have no upscale
      </label>
    {/if}
    <label class="block text-meta text-fg-2">
      What is it?
      <select
        class="select mt-1 w-full"
        bind:value={
          () => presetId, (id) => choose(presets.find((candidate) => candidate.id === id) ?? preset)
        }
      >
        <optgroup label="Built in">
          {#each presets.filter((p) => p.built_in) as p (p.id)}
            <option value={p.id}>{p.name}</option>
          {/each}
        </optgroup>
        {#if presets.some((p) => !p.built_in)}
          <optgroup label="Your own">
            {#each presets.filter((p) => !p.built_in) as p (p.id)}
              <option value={p.id}>{p.name}</option>
            {/each}
          </optgroup>
        {/if}
      </select>
    </label>
    {#if !folder}
      <SuggestSettings {root} {path} {presets} onuse={take} />
    {/if}
    <p class="text-body text-fg-2">
      {#if !changed}
        {preset.summary}.
      {:else if changedSummary}
        {changedSummary}, with your changes.
      {/if}
      {#if !overrides.engine}<span class="chip">{preset.basis_label}</span>{/if}
    </p>

    {#if engine}<MissingModel {engine} bind:engines />{/if}
    {#if engine?.installed && lines && lines < engine.min_lines}
      <p class="text-body text-warn-text" role="status">
        This video has {lines} lines and {engine.name} is advised from {engine.min_lines}. Another
        model may suit it better.
      </p>
    {/if}

    {#if engine?.cost === 'extreme'}
      <p class="text-body text-warn-text" role="status">
        {engine.name} is very slow. {engine.weak_at} Try a short preview first.
      </p>
    {/if}

    <details>
      <summary class="cursor-pointer py-1 text-meta text-fg-2">Change settings</summary>
      <div class="mt-1 space-y-2">
        <label class="block text-meta text-fg-2">
          Model
          <select class="select mt-1 w-full" bind:value={draft.engine}>
            {#each enlarging(engines, 'video') as m (m.id)}
              <option value={m.id} disabled={!m.installed}>
                {m.name}{m.cost === 'extreme' ? ' (very slow)' : ''}{m.installed
                  ? ''
                  : m.state === 'unavailable'
                    ? ' (cannot run here)'
                    : ' (not downloaded)'}
              </option>
            {/each}
          </select>
        </label>
        <div class="grid grid-cols-2 gap-2">
          <RenderOptions bind:height={draft.height} bind:motion={draft.motion} />
        </div>
        <ChoiceSelect
          label="Picture shape"
          choices={optionsStore.all.aspects}
          bind:value={draft.aspect}
          help
        />
        <CleanupOptions bind:steps={draft.cleanup} />
        {#if cards.length > 1}
          <label class="block text-meta text-fg-2">
            Graphics card
            <select class="select mt-1 w-full" bind:value={card}>
              <option value={null}>The first that is free</option>
              {#each cards as gpu (gpu.index)}
                <option value={gpu.index}>Card {gpu.index}: {gpu.name}</option>
              {/each}
            </select>
          </label>
        {/if}
        <OutputOptions bind:settings={draft.output_settings} bind:onExisting />
        <div class="flex flex-wrap gap-2">
          <button type="button" class="btn-sm" onclick={() => (asking = 'save')}>
            Save as preset
          </button>
          {#if !preset.built_in}
            <button type="button" class="btn-sm" disabled={!changed || busy} onclick={update}>
              Save changes
            </button>
            <button
              type="button"
              class="btn-sm"
              disabled={busy}
              onclick={() => (asking = 'delete')}
            >
              Delete preset
            </button>
          {/if}
        </div>
      </div>
    </details>
  </form>
</Step>
{#if folder}
  <Step number={3} title="Preview">
    <p class="text-body text-fg-2">Select one video to try the settings on it first.</p>
  </Step>
{:else if duration !== null}
  <Step number={3} title="Preview">
    <PreviewForm
      {root}
      {path}
      {duration}
      setting={{ preset_id: preset.id, overrides }}
      name={[
        preset.name,
        engine?.name,
        `${draft.height}p`,
        labelsOf(optionsStore.all.cleanups, draft.cleanup),
      ]
        .filter(Boolean)
        .join(', ')}
      installed={engine?.installed ?? false}
    />
    <details bind:open={excerpting}>
      <summary class="cursor-pointer py-1 text-meta text-fg-2">
        Add an excerpt to a blind round
      </summary>
      {#if excerpting}<ClipForm {root} {path} {duration} />{/if}
    </details>
  </Step>
{/if}
<Step number={4} title="Queue" pinned>
  <p class="text-body break-words text-fg-2">{what}</p>
  <button
    type="submit"
    form={id}
    class="btn btn-primary w-full"
    disabled={!engine?.installed || busy}
  >
    <Icon name="list" /> Queue
  </button>
</Step>

{#if asking === 'queue'}
  <ConfirmQueue name={name ?? ''} {request} onconfirm={queue} oncancel={() => (asking = '')} />
{:else if asking === 'delete'}
  <ConfirmDialog
    title="Delete {preset.name}?"
    message="Videos already in the queue keep their settings."
    onconfirm={remove}
    oncancel={() => (asking = '')}
  />
{:else if asking === 'save'}
  <SavePreset
    settings={own}
    kind={preset.source_kind}
    onsaved={added}
    onclose={() => (asking = '')}
  />
{/if}
