<!-- The steps after the pick: options, preview and queue, for what is chosen. -->
<script lang="ts">
  import EmptyState from '../ui/EmptyState.svelte';
  import Step from '../ui/Step.svelte';
  import PhotoFacts from './PhotoFacts.svelte';
  import PhotoOptions from './PhotoOptions.svelte';
  import PhotoPreview from './PhotoPreview.svelte';
  import PhotoQueue from './PhotoQueue.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { defaultOf, labelOf } from '#lib/choices.js';
  import { engineOf } from '#lib/photoRecipe.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { photoWork as work } from '#lib/stores/photoWork.svelte.js';
  import type {
    Engine,
    OnExisting,
    PhotoInfo,
    PhotoJobsRequest,
    PhotoOptions as Options,
    PhotoPreset,
    PhotoRecipe,
  } from '#lib/api/types.js';

  let {
    options,
    recipe = $bindable(),
    engines = $bindable(),
    presets = $bindable(),
    onqueued,
  }: {
    options: Options;
    recipe: PhotoRecipe;
    engines: Engine[];
    presets: PhotoPreset[];
    onqueued: () => void;
  } = $props();

  let onExisting = $state<OnExisting>(defaultOf(optionsStore.all.on_existing));
  let card = $state<number | null>(null);
  let info = $state.raw<PhotoInfo | null>(null);
  let error = $state('');

  const looked = $derived(work.looked);
  const engine = $derived(engines.find((one) => one.id === engineOf(recipe, options)));
  const installed = $derived(engine?.installed ?? false);
  const request = $derived<PhotoJobsRequest>({
    photos: work.chosen.map(({ root, entry }) => ({ root, path: entry.path })),
    ...$state.snapshot(recipe),
    on_existing: onExisting,
    card,
  });
  const name = $derived(
    [
      labelOf(options.scales, recipe.scale),
      engine?.name,
      recipe.settings.clean && labelOf(options.cleans, recipe.settings.clean),
    ]
      .filter(Boolean)
      .join(', ')
  );

  $effect(() => {
    info = null;
    error = '';
    if (!looked) return;
    let current = true;
    api.photoInfo(looked.root, looked.entry.path).then(
      (found) => {
        if (current) info = found;
      },
      (err: unknown) => {
        if (current) error = errorText(err);
      }
    );
    return () => (current = false);
  });
</script>

{#if work.chosen.length}
  <Step number={2} title="Options">
    {#if looked}<PhotoFacts name={looked.entry.name} {info} {error} scale={recipe.scale} />{/if}
    <PhotoOptions {options} bind:recipe bind:engines bind:presets bind:onExisting bind:card />
  </Step>
  <Step number={3} title="Preview">
    {#if looked && info}
      <PhotoPreview picked={looked} {info} {recipe} {name} {installed} />
    {:else if !looked}
      <p class="text-body text-fg-2">Press a photo in the folder to try the options on it first.</p>
    {:else if error}
      <p class="text-body text-fg-2">Choose another photo to try the options on.</p>
    {/if}
  </Step>
  <Step number={4} title="Queue" pinned>
    <PhotoQueue {request} {installed} {onqueued} />
  </Step>
{:else}
  <EmptyState
    icon="image"
    title="Choose photos first"
    description="One, several or a whole folder. The options, a preview and the queue follow here."
  />
{/if}
