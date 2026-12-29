<!-- What to make of the photos. What is right for most is in sight, the rest under More. -->
<script lang="ts">
  import MissingModel from '../models/MissingModel.svelte';
  import ChoiceSelect from '../ui/ChoiceSelect.svelte';
  import Segmented from '../ui/Segmented.svelte';
  import PhotoPresets from './PhotoPresets.svelte';
  import { rangeFill } from '#lib/actions/rangeFill.js';
  import { enlarging } from '#lib/kinds.js';
  import { engineOf } from '#lib/photoRecipe.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { systemStore } from '#lib/stores/system.svelte.js';
  import type {
    Engine,
    OnExisting,
    PhotoOptions,
    PhotoPreset,
    PhotoRecipe,
  } from '#lib/api/types.js';

  let {
    options,
    recipe = $bindable(),
    engines = $bindable(),
    presets = $bindable(),
    onExisting = $bindable(),
    card = $bindable(),
  }: {
    options: PhotoOptions;
    recipe: PhotoRecipe;
    engines: Engine[];
    presets: PhotoPreset[];
    onExisting: OnExisting;
    /** Only this graphics card may take them; null: any. */
    card: number | null;
  } = $props();

  const id = $props.id();
  const kind = $derived(options.kinds.find((choice) => choice.value === recipe.kind));
  const engine = $derived(engines.find((one) => one.id === engineOf(recipe, options)));
  const best = $derived(engines.find((one) => one.id === kind?.engine)?.name ?? kind?.engine);
  const cleans = $derived([
    { value: '', label: 'Nothing', help: '', default: true, supported: true, reason: null },
    ...options.cleans,
  ]);
  const cards = $derived(systemStore.data?.gpus ?? []);
</script>

<div class="space-y-3">
  <PhotoPresets bind:recipe bind:presets>
    <Segmented label="Size" choices={options.scales} bind:value={recipe.scale} />
    <ChoiceSelect label="What is it?" choices={options.kinds} bind:value={recipe.kind} help />
    {#if engine}<MissingModel {engine} bind:engines />{/if}
    <ChoiceSelect
      label="Clean first"
      choices={cleans}
      bind:value={
        () => recipe.settings.clean ?? '', (value) => (recipe.settings.clean = value || null)
      }
      help
    />
    <ChoiceSelect
      label="File type"
      choices={options.formats}
      bind:value={recipe.settings.format}
      help
    />
    <label class="flex min-h-8 items-center gap-2 text-body">
      <input type="checkbox" class="size-4" bind:checked={recipe.settings.location} />
      Keep where it was taken
    </label>
    <details>
      <summary class="cursor-pointer py-1 text-meta text-fg-2">More</summary>
      <div class="mt-1 space-y-3">
        <label class="block text-meta text-fg-2">
          Model
          <select class="select mt-1 w-full" bind:value={recipe.engine}>
            <option value={null}>Best for this kind ({best})</option>
            {#each enlarging(engines, 'photo') as one (one.id)}
              <option value={one.id} disabled={one.state === 'unavailable'}>
                {one.name}{one.cost === 'extreme' ? ' (very slow)' : ''}{one.installed
                  ? ''
                  : one.state === 'unavailable'
                    ? ' (cannot run here)'
                    : ' (not downloaded)'}
              </option>
            {/each}
          </select>
        </label>
        {#if engine}
          <p class="text-meta text-fg-3">{engine.good_for} Weak at: {engine.weak_at}</p>
        {/if}
        <div>
          <label class="flex justify-between text-meta text-fg-2" for="{id}-quality">
            Quality of a JPEG <span>{recipe.settings.quality}</span>
          </label>
          <input
            id="{id}-quality"
            type="range"
            class="range"
            min="50"
            max="100"
            bind:value={recipe.settings.quality}
            {@attach rangeFill(recipe.settings.quality)}
          />
        </div>
        <ChoiceSelect
          label="If the finished file is there"
          choices={optionsStore.all.on_existing}
          bind:value={onExisting}
          help
        />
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
      </div>
    </details>
  </PhotoPresets>
</div>
