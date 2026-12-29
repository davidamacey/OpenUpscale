<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import PhotoSteps from '#lib/components/photos/PhotoSteps.svelte';
  import QueueStrip from '#lib/components/queue/QueueStrip.svelte';
  import PhotoResults from '#lib/components/results/PhotoResults.svelte';
  import PickFolder from '#lib/components/photos/PickFolder.svelte';
  import UploadPanel from '#lib/components/upload/UploadPanel.svelte';
  import EmptyState from '#lib/components/ui/EmptyState.svelte';
  import ErrorState from '#lib/components/ui/ErrorState.svelte';
  import PageHeader from '#lib/components/ui/PageHeader.svelte';
  import PageShell from '#lib/components/ui/PageShell.svelte';
  import PickBar from '#lib/components/ui/PickBar.svelte';
  import SectionTabs from '#lib/components/ui/SectionTabs.svelte';
  import Segmented from '#lib/components/ui/Segmented.svelte';
  import Skeleton from '#lib/components/ui/Skeleton.svelte';
  import Step from '#lib/components/ui/Step.svelte';
  import WorkPanel from '#lib/components/ui/WorkPanel.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { rememberSection } from '#lib/lastSection.js';
  import { photoBasket } from '#lib/stores/basket.svelte.js';
  import { photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { photoSource } from '#lib/photoSource.js';
  import { photoWork as work, type Picked } from '#lib/stores/photoWork.svelte.js';
  import { UrlFilters } from '#lib/urlFilters.svelte.js';
  import { FROM, UPLOADS, type From } from '#lib/upload/from.js';
  import type { Engine, PhotoPreset, UploadSet } from '#lib/api/types.js';

  let roots = $state<string[] | null>(null);
  let engines = $state<Engine[]>([]);
  let presets = $state<PhotoPreset[]>([]);
  let error = $state('');
  let drawer = $state(false);
  let strip = $state<QueueStrip>();
  const address = new UrlFilters('/photos', { view: ['results'] });
  const results = $derived(address.values.view === 'results');
  const nameOf = (id: string) => engines.find((engine) => engine.id === id)?.name ?? id;
  const options = $derived(photoOptionsStore.data);
  const folders = $derived(work.chosen.filter(({ entry }) => entry.is_dir).length);

  async function load() {
    error = '';
    try {
      const [found, models, saved] = await Promise.all([
        api.roots(),
        api.engines(),
        api.photoPresets(),
        photoOptionsStore.load(),
      ]);
      if (!options) {
        error = photoOptionsStore.error;
        return;
      }
      work.begin(options, saved);
      if (!found.includes(work.root) && work.root !== UPLOADS) {
        work.root = found.includes('pictures') ? 'pictures' : (found[0] ?? UPLOADS);
        work.path = '';
      }
      [engines, presets, roots] = [models, saved, found];
    } catch (err) {
      error = errorText(err);
    }
  }

  const from = $derived<From>(work.root === UPLOADS ? 'upload' : 'folder');

  function turnTo(next: From) {
    work.root =
      next === 'upload' ? UPLOADS : roots?.includes('pictures') ? 'pictures' : (roots?.[0] ?? '');
    work.path = '';
  }

  async function openUpload(set: UploadSet, fresh: boolean) {
    [work.root, work.path] = [UPLOADS, set.path];
    if (!fresh || work.covers(UPLOADS, set.path)) return;
    // What was just uploaded is what is wanted. A single photo can be looked at right away.
    const only =
      set.ready === 1 ? await api.browsePhotos(UPLOADS, set.path, null).catch(() => null) : null;
    const [photo] = only?.items ?? [];
    if (photo && !photo.is_dir) {
      if (!work.has({ root: UPLOADS, entry: photo })) work.toggle({ root: UPLOADS, entry: photo });
    } else {
      work.toggle(folderOf(set.name, set.path));
    }
  }

  const folderOf = (name: string, path: string): Picked => ({
    root: UPLOADS,
    entry: { ...photoSource(`${UPLOADS}/${path}`).entry, name, is_dir: true, thumb_url: null },
  });

  onMount(() => {
    rememberSection(localStorage, '/photos');
    void load();
  });
</script>

<PageShell title="Photos">
  <PageHeader title="Photos" description="Pick them, choose how, look at a part first, and queue.">
    {#snippet actions()}
      {#if photoBasket.clips.length}
        <a href={resolve('/judge')} class="btn">
          Parts for the next round: {photoBasket.clips.length}
        </a>
      {/if}
    {/snippet}
  </PageHeader>

  <SectionTabs path="/photos" {results} />
  <QueueStrip bind:this={strip} media="photo" />

  {#if results}
    <div class="space-y-4"><PhotoResults {nameOf} /></div>
  {:else if error}
    <ErrorState message={error} onretry={load} />
  {:else if !roots || !options}
    <Skeleton />
  {:else}
    <div class="grid items-start gap-4 pb-20 lg:grid-cols-[minmax(0,1fr)_25rem] lg:pb-0">
      <Step number={1} title="Pick photos">
        {#snippet actions()}
          {#if work.chosen.length}
            <span class="text-body text-fg-2" role="status">{work.chosen.length} chosen</span>
            <button type="button" class="btn-sm" onclick={() => work.clear()}>Clear</button>
          {/if}
        {/snippet}
        <div class="max-w-sm">
          <Segmented label="Where from" hidden choices={FROM} bind:value={() => from, turnTo} />
        </div>
        {#if from === 'upload'}
          <UploadPanel
            media="photo"
            opened={work.path}
            onopen={openUpload}
            onremoved={(set) => work.forget(UPLOADS, set.path)}
          >
            {#snippet children(set)}
              <PickFolder roots={[UPLOADS]} extensions={options.extensions} base={set} />
            {/snippet}
          </UploadPanel>
        {:else if roots.length}
          <PickFolder {roots} extensions={options.extensions} />
        {:else}
          <EmptyState
            icon="folder"
            title="No folder is mounted"
            description="Set MEDIA_PICTURES in the .env file to the folder with your photos, and start the app again. Photos are only ever read there."
          />
        {/if}
      </Step>
      <WorkPanel title="Upscale photos" bind:open={drawer}>
        {#if work.recipe}
          <PhotoSteps
            {options}
            bind:recipe={work.recipe}
            bind:engines
            bind:presets
            onqueued={() => {
              void strip?.refresh();
              work.clear();
              drawer = false;
              scrollTo({ top: 0 });
            }}
          />
        {/if}
      </WorkPanel>
    </div>
    {#if work.chosen.length}
      <PickBar
        label="Chosen photos"
        text="{work.chosen.length} chosen{folders
          ? `, ${folders} of them ${folders === 1 ? 'a folder' : 'folders'}`
          : ''}"
        onnext={() => (drawer = true)}
      />
    {/if}
  {/if}
</PageShell>
