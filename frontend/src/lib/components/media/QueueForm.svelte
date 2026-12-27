<!-- Queues one file, or every video in a folder, for upscaling. -->
<script lang="ts">
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import Icon from '../ui/Icon.svelte';
  import OutputOptions from '../OutputOptions.svelte';
  import RenderOptions from '../RenderOptions.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { queuedNote } from '#lib/jobs.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { defaultOf, labelOf } from '#lib/choices.js';
  import type {
    Engine,
    Height,
    Motion,
    OnExisting,
    OutputSettings,
    Profile,
    SourceKind,
  } from '#lib/api/types.js';

  let {
    root,
    path,
    folder = false,
    engines,
    profiles,
  }: {
    root: string;
    path: string;
    folder?: boolean;
    engines: Engine[];
    profiles: Profile[];
  } = $props();

  let kind = $state<SourceKind | ''>('');
  let note = $state('');
  let engine = $state('');
  let height = $state<Height>(1080);
  let motion = $state<Motion>('auto');
  const options = optionsStore.all;
  let written = $state<OutputSettings>({
    codec: defaultOf(options.codecs),
    quality: defaultOf(options.qualities),
    bit_depth: defaultOf(options.bit_depths),
    container: defaultOf(options.containers),
    audio: defaultOf(options.audio),
  });
  let onExisting = $state<OnExisting>(defaultOf(options.on_existing));
  let busy = $state(false);
  let confirming = $state(false);

  /** Fills in the model saved on Judge for this kind of source. */
  function fill() {
    if (!kind) return;
    const label = labelOf(options.source_kinds, kind).toLowerCase();
    const saved = profiles.find((p) => p.source_kind === kind)?.engine;
    if (!saved) {
      note = `No model is saved for ${label} yet.`;
      return;
    }
    const found = engines.find((e) => e.id === saved);
    engine = found?.installed ? saved : '';
    note = engine ? '' : `${found?.name ?? saved} is saved for ${label} but not installed.`;
  }

  function submit(e: SubmitEvent) {
    e.preventDefault();
    // A folder can be a whole library.
    if (folder) confirming = true;
    else void queue();
  }

  async function queue() {
    confirming = false;
    busy = true;
    try {
      toast.success(
        queuedNote(
          await api.createJobs({
            root,
            path,
            engine,
            height,
            motion,
            output_settings: $state.snapshot(written),
            on_existing: onExisting,
          })
        )
      );
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<form class="space-y-2" onsubmit={submit}>
  <h3 class="text-body font-semibold">
    {folder ? 'Upscale every video in this folder' : 'Upscale the whole file'}
  </h3>
  <label class="block text-meta text-fg-2">
    Kind of source
    <select class="select mt-1 w-full" bind:value={kind} onchange={fill}>
      <option value="" disabled>Choose (optional)</option>
      {#each options.source_kinds as { value, label } (value)}
        <option {value}>{label}</option>
      {/each}
    </select>
  </label>
  {#if note}<p class="text-meta text-fg-2" role="status">{note}</p>{/if}
  <label class="block text-meta text-fg-2">
    Model
    <select class="select mt-1 w-full" required bind:value={engine}>
      <option value="" disabled>Choose a model</option>
      {#each engines.filter((m) => m.installed) as m (m.id)}
        <option value={m.id}>{m.name}</option>
      {/each}
    </select>
  </label>
  <div class="grid grid-cols-2 gap-2">
    <RenderOptions bind:height bind:motion />
  </div>
  <OutputOptions bind:settings={written} bind:onExisting />
  <button type="submit" class="btn" disabled={!engine || busy}>
    <Icon name="list" /> Queue
  </button>
</form>

{#if confirming}
  <ConfirmDialog
    title="Queue the folder?"
    message="Every video in {root}/{path} is added to the queue."
    confirmLabel="Queue them"
    onconfirm={queue}
    oncancel={() => (confirming = false)}
  />
{/if}
