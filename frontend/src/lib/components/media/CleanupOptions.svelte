<!-- The clean-up around the model: each on or off, in one strength. -->
<script lang="ts">
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import type { CleanupStep } from '#lib/api/types.js';

  let { steps = $bindable() }: { steps: CleanupStep[] } = $props();

  const id = $props.id();
  const choices = $derived(optionsStore.all.cleanups);

  /** In the order of the choices, so that the same ticks are always the same list. */
  function change(step: CleanupStep, on: boolean) {
    steps = choices
      .map((choice) => choice.value)
      .filter((value) => (value === step ? on : steps.includes(value)));
  }
</script>

<fieldset>
  <legend class="text-meta text-fg-2">Clean-up</legend>
  {#each choices as choice (choice.value)}
    <label class="mt-1 flex items-start gap-2 text-body">
      <input
        type="checkbox"
        class="mt-1"
        checked={steps.includes(choice.value)}
        aria-labelledby="{id}-{choice.value}"
        aria-describedby="{id}-{choice.value}-help"
        onchange={(e) => change(choice.value, e.currentTarget.checked)}
      />
      <span>
        <span id="{id}-{choice.value}">{choice.label}</span>
        <span id="{id}-{choice.value}-help" class="block text-meta text-fg-3">{choice.help}</span>
      </span>
    </label>
  {/each}
</fieldset>
