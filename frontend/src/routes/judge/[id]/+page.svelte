<script lang="ts">
  import { page } from '$app/state';
  import RoundView from '#lib/components/judge/RoundView.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
</script>

<PageShell title="Round">
  {#key page.params.id}
    <RoundView id={page.params.id ?? ''} />
  {/key}
</PageShell>
