<!-- Asks for a preview of the settings of a form, and of up to two others that were kept beside them. -->
<script lang="ts" module>
  export interface Kept<S> {
    name: string;
    setting: S;
  }
</script>

<script lang="ts" generics="S">
  import Icon from '../ui/Icon.svelte';

  let {
    setting,
    name,
    installed,
    ready,
    kept = $bindable([]),
    onask,
  }: {
    /** What the form is set to now, and how to call it. */
    setting: S;
    name: string;
    installed: boolean;
    /** There is a part to show, and nothing is being asked for. */
    ready: boolean;
    kept?: Kept<S>[];
    onask: (settings: S[]) => void;
  } = $props();

  const MOST = 3;
  const isKept = $derived(kept.some((k) => JSON.stringify(k.setting) === JSON.stringify(setting)));

  function ask() {
    const settings = kept.map((k) => k.setting);
    onask($state.snapshot(isKept ? settings : [...settings, setting]) as S[]);
  }
</script>

{#if kept.length}
  <ul class="space-y-1" aria-label="Settings to compare">
    {#each kept as other, i (JSON.stringify(other.setting))}
      <li class="flex items-center gap-2 text-body">
        <span class="min-w-0 flex-1 break-words">{other.name}</span>
        <button
          type="button"
          class="btn-sm btn-icon"
          aria-label="Leave out {other.name}"
          onclick={() => (kept = kept.filter((_, at) => at !== i))}
        >
          <Icon name="x" size={14} />
        </button>
      </li>
    {/each}
  </ul>
  {#if isKept}
    <p class="text-meta text-fg-2" role="status">
      Now change the settings above to what you want beside it.
    </p>
  {/if}
{/if}
<div class="flex flex-wrap gap-2">
  <button type="button" class="btn" disabled={!installed || !ready} onclick={ask}>
    <Icon name="columns-2" /> Preview
  </button>
  {#if kept.length < MOST - 1}
    <button
      type="button"
      class="btn"
      disabled={!installed || isKept}
      onclick={() => (kept = [...kept, { name, setting }])}
    >
      <Icon name="plus" /> Compare with other settings
    </button>
  {/if}
</div>
