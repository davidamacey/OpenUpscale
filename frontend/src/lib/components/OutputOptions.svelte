<!-- How the finished file is written. Quality is in sight; the rest is right for most people as it is. -->
<script lang="ts">
  import ChoiceSelect from './ui/ChoiceSelect.svelte';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import type { OnExisting, OutputSettings } from '#lib/api/types.js';

  let {
    settings = $bindable(),
    onExisting = $bindable(),
  }: { settings: OutputSettings; onExisting: OnExisting } = $props();

  const options = $derived(optionsStore.all);
  const codec = $derived(options.codecs.find((choice) => choice.value === settings.codec));
  const depths = $derived(
    options.bit_depths.map((depth) =>
      codec?.bit_depths.includes(depth.value)
        ? depth
        : { ...depth, supported: false, reason: `not with ${codec?.label}` }
    )
  );

  // A codec that lacks the chosen depth takes the one it has.
  $effect(() => {
    if (codec?.bit_depths.length && !codec.bit_depths.includes(settings.bit_depth)) {
      settings.bit_depth = codec.bit_depths[0];
    }
  });
</script>

<ChoiceSelect label="Quality" choices={options.qualities} bind:value={settings.quality} help />
<details>
  <summary class="cursor-pointer py-1 text-meta text-fg-2">More file options</summary>
  <div class="mt-1 grid gap-2 sm:grid-cols-2">
    <ChoiceSelect label="Codec" choices={options.codecs} bind:value={settings.codec} help />
    <ChoiceSelect label="Bit depth" choices={depths} bind:value={settings.bit_depth} help />
    <ChoiceSelect
      label="File type"
      choices={options.containers}
      bind:value={settings.container}
      help
    />
    <ChoiceSelect label="Sound" choices={options.audio} bind:value={settings.audio} help />
    <ChoiceSelect
      label="If the finished file is there"
      choices={options.on_existing}
      bind:value={onExisting}
      help
    />
  </div>
</details>
