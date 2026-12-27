<!-- What people prefer. It is kept in the database; what belongs to the machine is in the .env file. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Preferences, Preset } from '#lib/api/types.js';

  let draft = $state<Preferences | null>(null);
  let gpuGb = $state(0);
  let presets = $state<Preset[]>([]);
  let error = $state('');
  let busy = $state(false);

  function show(kept: Preferences) {
    draft = kept;
    gpuGb = kept.min_free_gpu_mb / 1024;
  }

  async function load() {
    error = '';
    try {
      const [kept, all] = await Promise.all([api.preferences(), api.presets()]);
      presets = all;
      show(kept);
    } catch (err) {
      error = errorText(err);
    }
  }

  async function save(e: SubmitEvent) {
    e.preventDefault();
    if (!draft) return;
    busy = true;
    try {
      show(await api.savePreferences({ ...draft, min_free_gpu_mb: Math.round(gpuGb * 1024) }));
      toast.success('Saved');
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }

  onMount(() => void load());
</script>

<section class="surface space-y-3 p-4">
  <h2 class="text-title font-semibold">Preferences</h2>
  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else if draft}
    <form class="space-y-3" onsubmit={save}>
      <div class="grid gap-3 sm:grid-cols-3">
        <label class="block text-meta text-fg-2">
          Preset to start with
          <select class="select mt-1 w-full" bind:value={draft.default_preset}>
            <option value={null}>The one made for the media folder</option>
            {#each presets as preset (preset.id)}
              <option value={preset.id}>{preset.name}</option>
            {/each}
          </select>
          <span class="mt-1 block text-fg-3">Until you choose another for a media folder.</span>
        </label>
        <label class="block text-meta text-fg-2">
          Space to keep free (GB)
          <input
            class="input mt-1 w-full"
            type="number"
            min="0"
            max="100000"
            required
            bind:value={draft.min_free_disk_gb}
          />
          <span class="mt-1 block text-fg-3">
            In the output folder. With less, the queue waits.
          </span>
        </label>
        <label class="block text-meta text-fg-2">
          Card memory to find free (GB)
          <input
            class="input mt-1 w-full"
            type="number"
            min="1"
            max="900"
            step="any"
            required
            bind:value={gpuGb}
          />
          <span class="mt-1 block text-fg-3">
            A card with less takes no work until other programs have left it.
          </span>
        </label>
      </div>
      <button type="submit" class="btn btn-primary" disabled={busy}>Save</button>
    </form>
  {:else}
    <p class="text-body text-fg-2" role="status">Loading</p>
  {/if}
</section>
