<!-- Asks for a name and saves the settings of the form as a preset of one's own. -->
<script lang="ts">
  import { untrack } from 'svelte';
  import Modal from '../Modal.svelte';
  import ChoiceSelect from '../ui/ChoiceSelect.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { defaultOf } from '#lib/choices.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Preset, PresetRequest, SourceKind } from '#lib/api/types.js';

  let {
    settings,
    kind: kindAtFirst,
    onsaved,
    onclose,
  }: {
    settings: Omit<PresetRequest, 'name' | 'source_kind'>;
    kind: SourceKind | null;
    onsaved: (preset: Preset) => void;
    onclose: () => void;
  } = $props();

  const kinds = optionsStore.all.source_kinds;
  let name = $state('');
  let kind = $state<SourceKind>(untrack(() => kindAtFirst) ?? defaultOf(kinds));
  let busy = $state(false);

  async function save(e: SubmitEvent) {
    e.preventDefault();
    busy = true;
    try {
      onsaved(await api.createPreset({ ...settings, name, source_kind: kind }));
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<Modal title="Save as preset" {onclose}>
  <form class="space-y-3" onsubmit={save}>
    <label class="block text-meta text-fg-2">
      Name
      <input class="input mt-1 w-full" required maxlength="120" bind:value={name} />
    </label>
    <ChoiceSelect label="Kind of source" choices={kinds} bind:value={kind} />
    <p class="text-meta text-fg-2">
      {settings.engine
        ? 'It always uses the model chosen in the form.'
        : 'It uses the model you judged best for this kind, now and later.'}
    </p>
    <button type="submit" class="btn" disabled={busy || !name.trim()}>Save</button>
  </form>
</Modal>
