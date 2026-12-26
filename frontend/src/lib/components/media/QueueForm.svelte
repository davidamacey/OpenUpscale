<!-- Queues one file, or every video in a folder, for upscaling. -->
<script lang="ts">
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import Icon from '../ui/Icon.svelte';
  import RenderOptions from '../RenderOptions.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Height, Motion } from '#lib/api/types.js';

  let {
    root,
    path,
    folder = false,
    engines,
  }: { root: string; path: string; folder?: boolean; engines: Engine[] } = $props();

  let engine = $state('');
  let height = $state<Height>(1080);
  let motion = $state<Motion>('auto');
  let busy = $state(false);
  let confirming = $state(false);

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
      const jobs = await api.createJobs({ root, path, engine, height, motion });
      toast.success(jobs.length === 1 ? 'Queued 1 video' : `Queued ${jobs.length} videos`);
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
