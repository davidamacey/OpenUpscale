<!-- Makes a blind round of the excerpts picked on Videos, or of the areas picked on Photos. -->
<script lang="ts">
  import { resolve } from '$app/paths';
  import { goto } from '$app/navigation';
  import Icon from '../ui/Icon.svelte';
  import RenderOptions from '../RenderOptions.svelte';
  import ChoiceSelect from '../ui/ChoiceSelect.svelte';
  import Segmented from '../ui/Segmented.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { formatTime } from '#lib/format.js';
  import { MAX_CLIPS, MAX_ENGINES, MIN_ENGINES } from '#lib/basket.js';
  import { enlarging } from '#lib/kinds.js';
  import { fitted, sideFor } from '#lib/photoArea.js';
  import { basket, photoBasket } from '#lib/stores/basket.svelte.js';
  import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type {
    Engine,
    Height,
    Media,
    Motion,
    PhotoKind,
    PhotoScale,
    SourceKind,
  } from '#lib/api/types.js';

  let { engines }: { engines: Engine[] } = $props();

  const id = $props.id();
  const MEDIA = [
    { value: 'video' as const, label: 'Videos' },
    { value: 'photo' as const, label: 'Photos' },
  ];
  let media = $state<Media>(photoBasket.clips.length && !basket.clips.length ? 'photo' : 'video');
  let name = $state('');
  let kind = $state<SourceKind>('live-action');
  let photoKind = $state<PhotoKind>('photo');
  let heldOut = $state(false);
  let height = $state<Height>(1080);
  let motion = $state<Motion>('auto');
  let scale = $state<PhotoScale>(2);
  let ticked = $state<string[]>([]);
  let busy = $state(false);

  const photos = $derived(photoOptionsStore.data);
  const picked = $derived(media === 'photo' ? photoBasket : basket);
  const models = $derived(enlarging(engines, media));
  const chosen = $derived(ticked.filter((one) => models.some((engine) => engine.id === one)));
  const cropped = $derived(
    media === 'photo' &&
      photoBasket.clips.some(({ area }) => Math.max(area.w, area.h) > sideFor(scale))
  );
  const ready = $derived(
    name.trim().length > 0 &&
      picked.clips.length > 0 &&
      chosen.length >= MIN_ENGINES &&
      chosen.length <= MAX_ENGINES
  );
  const clips = $derived(
    media === 'photo'
      ? photoBasket.clips.map(({ root, path, area }) => ({
          file: `${root}/${path}`,
          part: `${area.w} x ${area.h} at ${area.x}, ${area.y}`,
        }))
      : basket.clips.map(({ root, path, start_s, seconds }) => ({
          file: `${root}/${path}`,
          part: `${formatTime(start_s)} + ${seconds} s`,
        }))
  );

  async function create(e: SubmitEvent) {
    e.preventDefault();
    busy = true;
    const about = { name: name.trim(), held_out: heldOut, engines: $state.snapshot(chosen) };
    try {
      const round =
        media === 'photo'
          ? await api.createPhotoRound({
              ...about,
              source_kind: photoKind,
              scale,
              clips: photoBasket.clips.map((c) => ({ ...c, area: fitted(c.area, scale) })),
            })
          : await api.createRound({
              ...about,
              source_kind: kind,
              height,
              motion,
              clips: $state.snapshot(basket.clips),
            });
      picked.clear();
      await goto(resolve('/judge/[id]', { id: round.id }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<form class="surface space-y-4 p-4" aria-labelledby={id} onsubmit={create}>
  <div class="flex flex-wrap items-center justify-between gap-2">
    <h2 {id} class="text-title font-semibold">New blind round</h2>
    {#if photos}
      <div class="w-full sm:w-56">
        <Segmented label="A round of" hidden choices={MEDIA} bind:value={media} />
      </div>
    {/if}
  </div>

  <div>
    <p class="mb-1 text-meta text-fg-2">
      {media === 'photo' ? 'Areas' : 'Clips'} ({clips.length} of {MAX_CLIPS})
    </p>
    {#each clips as clip, i (`${clip.file}/${clip.part}`)}
      <div class="flex items-center gap-2 py-1 text-body">
        <span class="min-w-0 flex-1 break-all">{clip.file}</span>
        <span class="chip">{clip.part}</span>
        <button
          type="button"
          class="btn-sm btn-ghost btn-icon"
          aria-label="Remove {clip.file}"
          onclick={() => picked.remove(i)}
        >
          <Icon name="trash-2" size={14} />
        </button>
      </div>
    {:else}
      <p class="text-body text-fg-2">
        {#if media === 'photo'}
          Pick parts of photos on
          <a class="text-accent underline" href={resolve('/photos')}>Photos</a>, below a preview.
        {:else}
          Pick excerpts on <a class="text-accent underline" href={resolve('/videos')}>Videos</a>.
        {/if}
      </p>
    {/each}
    {#if cropped}
      <p class="text-meta text-fg-2">
        At {scale}x a round shows the middle {sideFor(scale)} x {sideFor(scale)} pixels of a larger area.
      </p>
    {/if}
  </div>

  <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
    <label class="block text-meta text-fg-2">
      Name
      <input class="input mt-1 w-full" maxlength="120" required bind:value={name} />
    </label>
    {#if media === 'photo' && photos}
      <ChoiceSelect label="Kind of source" choices={photos.kinds} bind:value={photoKind} />
      <ChoiceSelect label="Size" choices={photos.scales} bind:value={scale} />
    {:else}
      <ChoiceSelect
        label="Kind of source"
        choices={optionsStore.all.source_kinds}
        bind:value={kind}
      />
      <RenderOptions bind:height bind:motion />
    {/if}
  </div>

  <label class="flex items-center gap-2 text-body">
    <input type="checkbox" bind:checked={heldOut} />
    Held-out {media === 'photo' ? 'parts' : 'clips'} (counted by the six of eight rule)
  </label>

  <fieldset>
    <legend class="mb-1 text-meta text-fg-2">
      Models to compare ({MIN_ENGINES} to {MAX_ENGINES})
    </legend>
    <div class="flex flex-wrap gap-x-4 gap-y-2">
      {#each models as engine (engine.id)}
        <label class="flex items-center gap-2 text-body {engine.installed ? '' : 'text-fg-3'}">
          <input
            type="checkbox"
            value={engine.id}
            disabled={!engine.installed ||
              (chosen.length >= MAX_ENGINES && !chosen.includes(engine.id))}
            bind:group={ticked}
          />
          {engine.name}{engine.cost === 'extreme' ? ' (very slow)' : ''}{engine.installed
            ? ''
            : ' (not installed)'}
        </label>
      {/each}
    </div>
  </fieldset>

  <button type="submit" class="btn btn-primary" disabled={!ready || busy}>Create round</button>
</form>
