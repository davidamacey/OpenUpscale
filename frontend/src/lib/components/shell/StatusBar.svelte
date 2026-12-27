<script lang="ts">
  import { resolve } from '$app/paths';
  import { formatMb } from '#lib/format.js';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { sessionStore } from '#lib/stores/session.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import { systemStore } from '#lib/stores/system.svelte.js';

  async function signOut(): Promise<void> {
    try {
      await api.signOut();
      // A new page: nothing of the household stays in this one.
      location.reload();
    } catch (err) {
      toast.error(errorText(err));
    }
  }
</script>

<header
  class="flex min-h-11 flex-wrap items-center justify-end gap-2 border-b border-line px-4 py-2 md:px-6"
>
  {#if systemStore.error}
    <a href={resolve('/settings')} class="chip chip-danger">API not reachable</a>
  {:else if systemStore.data}
    <a
      href={resolve('/settings')}
      class="chip {systemStore.data.worker_online ? 'chip-success' : 'chip-danger'}"
    >
      Worker {systemStore.data.worker_online ? 'online' : 'offline'}
    </a>
    {#each systemStore.data.gpus.filter((g) => g.online) as gpu (gpu.index)}
      <span class="chip" title={gpu.name}>
        GPU {gpu.index}: {formatMb(gpu.memory_used_mb)} / {formatMb(gpu.memory_total_mb)}
      </span>
    {/each}
  {/if}
  {#if sessionStore.data?.mode === 'passphrase'}
    <button type="button" class="btn-sm" onclick={signOut}>Sign out</button>
  {:else if sessionStore.data?.sign_out_url}
    <a href={sessionStore.data.sign_out_url} rel="external" class="btn-sm">Sign out</a>
  {/if}
</header>
