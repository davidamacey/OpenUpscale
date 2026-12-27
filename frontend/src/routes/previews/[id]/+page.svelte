<script lang="ts">
  import { page } from '$app/state';
  import PreviewView from '#lib/components/preview/PreviewView.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
</script>

<PageShell title="Preview">
  {#key page.params.id}
    <PreviewView id={page.params.id ?? ''} />
  {/key}
</PageShell>
