<!-- Which media folder is open, and the way back up. -->
<script lang="ts">
  let {
    roots,
    root = $bindable(),
    path,
    onopen,
  }: { roots: string[]; root: string; path: string; onopen: (path: string) => void } = $props();

  const crumbs = $derived(
    path
      .split('/')
      .filter(Boolean)
      .map((name, i, all) => ({ name, path: all.slice(0, i + 1).join('/') }))
  );
</script>

<select
  class="select w-auto"
  aria-label="Media folder"
  bind:value={root}
  onchange={() => onopen('')}
>
  {#each roots as name (name)}
    <option value={name}>{name}</option>
  {/each}
</select>
<button type="button" class="btn-sm btn-ghost" onclick={() => onopen('')}>Top</button>
{#each crumbs as crumb (crumb.path)}
  <span class="text-fg-3" aria-hidden="true">/</span>
  <button
    type="button"
    class="btn-sm btn-ghost max-w-60"
    title={crumb.name}
    onclick={() => onopen(crumb.path)}
  >
    <span class="truncate">{crumb.name}</span>
  </button>
{/each}
