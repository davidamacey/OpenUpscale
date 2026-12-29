<!--
  The version, the licences of the models, and a report to paste into a question.
  `bare` drops the card and its heading, for the About dialog.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import LogView from '../LogView.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { diagnosis } from '#lib/diagnosis.js';
  import { optionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, System } from '#lib/api/types.js';

  let { system, bare = false }: { system: System; bare?: boolean } = $props();

  let engines = $state<Engine[]>([]);
  let report = $state('');
  let error = $state('');

  async function load() {
    error = '';
    try {
      engines = await api.engines();
    } catch (err) {
      error = errorText(err);
    }
  }

  async function copy() {
    try {
      report = diagnosis(system, optionsStore.all, engines, await api.queue());
    } catch (err) {
      toast.error(errorText(err));
      return;
    }
    try {
      await navigator.clipboard.writeText(report);
      toast.success('Copied');
    } catch {
      // Browsers only allow it on HTTPS and on this machine; the text is on the page to select.
      toast.error('The browser does not allow copying here: select the text below');
    }
  }

  onMount(() => void load());
</script>

<section class={['space-y-3', !bare && 'surface p-4']}>
  <div class="flex flex-wrap items-center justify-end gap-2">
    {#if !bare}<h2 class="mr-auto text-title font-semibold">About</h2>{/if}
    <button type="button" class="btn" disabled={!engines.length} onclick={copy}>
      Copy a report for help
    </button>
  </div>
  <p class="text-body text-fg-2">
    OpenUpscale {system.version}, licensed under the GNU AGPL, version 3:
    <a class="underline" href="https://github.com/davidamacey/OpenUpscale">source code</a> and
    <a class="underline" href="https://davidamacey.github.io/OpenUpscale/">documentation</a>. The
    report names your graphics card, models and free space, and no folder, address or password.
  </p>
  {#if report}<LogView text={report} />{/if}
  {#if error}
    <ErrorState message={error} onretry={load} />
  {:else}
    <details>
      <summary class="cursor-pointer py-1 text-meta text-fg-2">Licences of the models</summary>
      <dl class="mt-1 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-body">
        {#each engines as engine (engine.id)}
          <dt class="text-fg-3">{engine.name}</dt>
          <dd>
            {engine.licence}
            {#if engine.credit}
              <p class="text-meta break-words text-fg-3">{engine.credit}</p>
              <p class="flex gap-3 text-meta">
                <a
                  class="underline"
                  href={engine.page}
                  target="_blank"
                  rel="external noreferrer"
                  aria-label="About this model: {engine.name}"
                >
                  About this model
                </a>
                {#if engine.licence_page}
                  <a
                    class="underline"
                    href={engine.licence_page}
                    target="_blank"
                    rel="external noreferrer"
                    aria-label="Licence of {engine.name}"
                  >
                    Licence
                  </a>
                {/if}
              </p>
            {/if}
          </dd>
        {/each}
      </dl>
    </details>
  {/if}
</section>
