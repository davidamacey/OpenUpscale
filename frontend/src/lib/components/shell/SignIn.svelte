<script lang="ts">
  import { sessionStore } from '#lib/stores/session.svelte.js';

  let passphrase = $state('');
  let message = $state('');
  let busy = $state(false);

  async function submit(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    busy = true;
    message = await sessionStore.signIn(passphrase);
    busy = false;
    passphrase = '';
  }
</script>

<svelte:head>
  <title>Sign in | OpenUpscale</title>
</svelte:head>

<main class="mx-auto flex min-h-dvh max-w-sm flex-col justify-center p-4">
  <form class="surface space-y-3 p-4" onsubmit={submit}>
    <h1 class="flex items-center gap-2 text-title font-semibold">
      <img src="/favicon.svg" alt="" class="size-6" /> OpenUpscale
    </h1>
    <label class="block space-y-1 text-body">
      <span>Household passphrase</span>
      <input
        class="input w-full"
        type="password"
        autocomplete="current-password"
        maxlength="200"
        required
        bind:value={passphrase}
      />
    </label>
    {#if message}
      <p class="text-body text-danger-text" role="alert">{message}</p>
    {/if}
    <button class="btn btn-primary w-full" disabled={busy}>
      {busy ? 'Signing in' : 'Sign in'}
    </button>
  </form>
</main>
