<script lang="ts">
  import { errorText } from '#lib/api/client.js';
  import type { PagedList } from '#lib/pagedList.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';

  let { list }: { list: Pick<PagedList<unknown>, 'cursor' | 'loading' | 'more'> } = $props();
</script>

{#if list.cursor}
  <button
    type="button"
    class="btn"
    disabled={list.loading}
    onclick={() => list.more().catch((err: unknown) => toast.error(errorText(err)))}
  >
    Load more
  </button>
{/if}
