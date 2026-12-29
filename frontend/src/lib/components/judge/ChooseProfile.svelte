<!-- After the reveal: make one of the round's models the choice for its kind of source. -->
<script lang="ts">
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { followers } from '#lib/lastPreset.js';
  import { kindLabel } from '#lib/kinds.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Round } from '#lib/api/types.js';

  let { round, engines }: { round: Round; engines: Engine[] } = $props();

  let chosen = $state('');
  const compared = $derived(
    engines.filter((e) => round.clips.some((c) => c.outputs.some((o) => o.engine === e.id)))
  );

  const kind = $derived(kindLabel(round.source_kind).toLowerCase());

  async function save() {
    try {
      await api.setProfile(round.source_kind, { engine: chosen, round_id: round.id });
      const name = engines.find((e) => e.id === chosen)?.name;
      if (round.media === 'photo') {
        toast.success(`${name} is now used for ${kind}`);
        return;
      }
      const used = followers(await api.presets(), round.source_kind);
      toast.success(`${name} is now used by the preset ${used}`);
    } catch (err) {
      toast.error(errorText(err));
    }
  }
</script>

<div class="surface flex flex-wrap items-center gap-2 p-3">
  <label class="flex flex-wrap items-center gap-2 text-body">
    Model to use for {kind}
    <select class="select w-auto" bind:value={chosen}>
      <option value="" disabled>Choose a model</option>
      {#each compared as engine (engine.id)}
        <option value={engine.id}>{engine.name}</option>
      {/each}
    </select>
  </label>
  <button type="button" class="btn" disabled={!chosen} onclick={save}>Use it</button>
</div>
