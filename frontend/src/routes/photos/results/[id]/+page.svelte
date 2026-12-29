<script lang="ts">
  import { page } from '$app/state';
  import ResultView from '#lib/components/results/ResultView.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
</script>

<PageShell title="Result">
  {#key page.params.id}
    <ResultView id={page.params.id ?? ''} />
  {/key}
</PageShell>
