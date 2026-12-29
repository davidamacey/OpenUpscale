<!-- The two halves of Videos and of Photos: making upscales, and looking at them. -->
<script lang="ts">
  import { resolve } from '$app/paths';

  let { path, results }: { path: '/videos' | '/photos'; results: boolean } = $props();

  const TABS = $derived([
    { to: path, label: 'Upscale', current: !results },
    { to: `${path}?view=results` as const, label: 'Results', current: results },
  ]);
</script>

<nav aria-label="Section" class="mb-5 flex gap-1 border-b border-line-strong">
  {#each TABS as tab (tab.label)}
    <a
      href={resolve(tab.to)}
      aria-current={tab.current ? 'page' : undefined}
      class="-mb-px flex min-h-11 items-center border-b-2 px-4 text-body {tab.current
        ? 'border-accent font-semibold text-fg-1'
        : 'border-transparent text-fg-2 hover:text-fg-1'}"
    >
      {tab.label}
    </a>
  {/each}
</nav>
