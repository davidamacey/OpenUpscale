<!-- Saved photo settings: start from them, save the form as one, or delete one. -->
<script lang="ts">
  import type { Snippet } from 'svelte';
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import Modal from '../Modal.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { recipeOf } from '#lib/photoRecipe.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { PhotoPreset, PhotoRecipe } from '#lib/api/types.js';

  let {
    recipe = $bindable(),
    presets = $bindable(),
    children,
  }: {
    recipe: PhotoRecipe;
    presets: PhotoPreset[];
    /** The settings. */ children: Snippet;
  } = $props();

  let asking = $state<'' | 'save' | 'delete'>('');
  let name = $state('');
  let first = $state(false);
  let busy = $state(false);

  /** The preset that the form is set to now. */
  const current = $derived(
    presets.find((one) => JSON.stringify(recipeOf(one)) === JSON.stringify(recipeOf(recipe)))
  );

  async function attempt(work: () => Promise<string>) {
    busy = true;
    try {
      toast.success(await work());
      asking = '';
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  function save(e: SubmitEvent) {
    e.preventDefault();
    void attempt(async () => {
      const saved = await api.createPhotoPreset({
        ...recipeOf($state.snapshot(recipe)),
        name: name.trim(),
        default: first,
      });
      presets = [
        ...presets.map((one) => (saved.default ? { ...one, default: false } : one)),
        saved,
      ];
      name = '';
      return `Saved ${saved.name}`;
    });
  }

  const remove = (preset: PhotoPreset) =>
    attempt(async () => {
      await api.deletePhotoPreset(preset.id);
      presets = presets.filter((one) => one.id !== preset.id);
      return `Deleted ${preset.name}`;
    });
</script>

{#if presets.length}
  <label class="block text-meta text-fg-2">
    Preset
    <select
      class="select mt-1 w-full"
      value={current?.id ?? ''}
      onchange={(e) => {
        const next = presets.find((one) => one.id === e.currentTarget.value);
        if (next) recipe = recipeOf(next);
      }}
    >
      <option value="" disabled>Your own choice</option>
      {#each presets as one (one.id)}
        <option value={one.id}>{one.name}</option>
      {/each}
    </select>
  </label>
{/if}
{@render children()}
<div class="flex flex-wrap gap-2">
  {#if current}
    <button type="button" class="btn-sm" onclick={() => (asking = 'delete')}>Delete preset</button>
  {:else}
    <button type="button" class="btn-sm" onclick={() => (asking = 'save')}>Save as preset</button>
  {/if}
</div>

{#if asking === 'save'}
  <Modal title="Save as preset" onclose={() => (asking = '')}>
    <form class="space-y-3" onsubmit={save}>
      <label class="block text-meta text-fg-2">
        Name
        <input class="input mt-1 w-full" required maxlength="120" bind:value={name} />
      </label>
      <label class="flex items-center gap-2 text-body">
        <input type="checkbox" bind:checked={first} />
        Photos starts with these settings
      </label>
      <button type="submit" class="btn btn-primary" disabled={busy || !name.trim()}>Save</button>
    </form>
  </Modal>
{:else if asking === 'delete' && current}
  <ConfirmDialog
    title="Delete {current.name}?"
    message="Photos already in the queue keep their settings."
    onconfirm={() => remove(current)}
    oncancel={() => (asking = '')}
  />
{/if}
