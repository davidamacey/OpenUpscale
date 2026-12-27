<script lang="ts">
  import { resolve } from '$app/paths';
  import { goto } from '$app/navigation';
  import Icon from '../ui/Icon.svelte';
  import RenderOptions from '../RenderOptions.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { SOURCE_KINDS, sourceKinds } from '#lib/api/options.js';
  import { formatTime } from '#lib/format.js';
  import { MAX_CLIPS, MAX_ENGINES, MIN_ENGINES } from '#lib/basket.js';
  import { basket } from '#lib/stores/basket.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Height, Motion, SourceKind } from '#lib/api/types.js';

  let { engines }: { engines: Engine[] } = $props();

  let name = $state('');
  let kind = $state<SourceKind>('live-action');
  let heldOut = $state(false);
  let height = $state<Height>(1080);
  let motion = $state<Motion>('auto');
  let chosen = $state<string[]>([]);
  let busy = $state(false);

  const ready = $derived(
    name.trim().length > 0 &&
      basket.clips.length > 0 &&
      chosen.length >= MIN_ENGINES &&
      chosen.length <= MAX_ENGINES
  );

  async function create(e: SubmitEvent) {
    e.preventDefault();
    busy = true;
    try {
      const round = await api.createRound({
        name: name.trim(),
        source_kind: kind,
        held_out: heldOut,
        height,
        motion,
        clips: $state.snapshot(basket.clips),
        engines: $state.snapshot(chosen),
      });
      basket.clear();
      await goto(resolve('/judge/[id]', { id: round.id }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<form class="surface space-y-4 p-4" onsubmit={create}>
  <h2 class="text-title font-semibold">New blind round</h2>

  <div>
    <p class="mb-1 text-meta text-fg-2">Clips ({basket.clips.length} of {MAX_CLIPS})</p>
    {#each basket.clips as clip, i (`${clip.root}/${clip.path}/${clip.start_s}/${clip.seconds}`)}
      <div class="flex items-center gap-2 py-1 text-body">
        <span class="min-w-0 flex-1 break-all">{clip.root}/{clip.path}</span>
        <span class="chip">{formatTime(clip.start_s)} + {clip.seconds} s</span>
        <button
          type="button"
          class="btn-sm btn-ghost btn-icon"
          aria-label="Remove {clip.path}"
          onclick={() => basket.remove(i)}
        >
          <Icon name="trash-2" size={14} />
        </button>
      </div>
    {:else}
      <p class="text-body text-fg-2">
        Pick excerpts on <a class="text-accent underline" href={resolve('/videos')}>Videos</a>.
      </p>
    {/each}
  </div>

  <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
    <label class="block text-meta text-fg-2">
      Name
      <input class="input mt-1 w-full" maxlength="120" required bind:value={name} />
    </label>
    <label class="block text-meta text-fg-2">
      Kind of source
      <select class="select mt-1 w-full" bind:value={kind}>
        {#each sourceKinds as value (value)}
          <option {value}>{SOURCE_KINDS[value]}</option>
        {/each}
      </select>
    </label>
    <RenderOptions bind:height bind:motion />
  </div>

  <label class="flex items-center gap-2 text-body">
    <input type="checkbox" bind:checked={heldOut} />
    Held-out clips (counted by the six of eight rule)
  </label>

  <fieldset>
    <legend class="mb-1 text-meta text-fg-2">
      Models to compare ({MIN_ENGINES} to {MAX_ENGINES})
    </legend>
    <div class="flex flex-wrap gap-x-4 gap-y-2">
      {#each engines as engine (engine.id)}
        <label class="flex items-center gap-2 text-body {engine.installed ? '' : 'text-fg-3'}">
          <input
            type="checkbox"
            value={engine.id}
            disabled={!engine.installed ||
              (chosen.length >= MAX_ENGINES && !chosen.includes(engine.id))}
            bind:group={chosen}
          />
          {engine.name}{engine.installed ? '' : ' (not installed)'}
        </label>
      {/each}
    </div>
  </fieldset>

  <button type="submit" class="btn btn-primary" disabled={!ready || busy}>Create round</button>
</form>
