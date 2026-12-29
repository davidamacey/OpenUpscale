<!-- One round: wait for the renders, judge clip by clip, save once, then see the names. -->
<script lang="ts">
  import { onMount } from 'svelte';
  import { resolve } from '$app/paths';
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import ErrorState from '../ui/ErrorState.svelte';
  import PageHeader from '../ui/PageHeader.svelte';
  import Skeleton from '../ui/Skeleton.svelte';
  import SyncedViewer from '../viewer/SyncedViewer.svelte';
  import ChooseProfile from './ChooseProfile.svelte';
  import RoundProgress from './RoundProgress.svelte';
  import ScoreSheet from './ScoreSheet.svelte';
  import { api } from '#lib/api/index.js';
  import { ApiError, errorText } from '#lib/api/client.js';
  import { clipText } from '#lib/clipText.js';
  import { gradeNote, isPending, progress } from '#lib/grade.js';
  import { kindLabel } from '#lib/kinds.js';
  import { poll } from '#lib/poll.js';
  import { dropDraft, loadDraft, saveDraft, toScores, unmarked, type Draft } from '#lib/scoring.js';
  import { photoOptionsStore } from '#lib/stores/options.svelte.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Engine, Round } from '#lib/api/types.js';

  let { id }: { id: string } = $props();

  let round = $state<Round | null>(null);
  let engines = $state<Engine[]>([]);
  let draft = $state<Draft>({});
  let index = $state(0);
  let error = $state('');
  let confirming = $state(false);
  let saving = $state(false);
  let broken = $state<Record<string, boolean>>({});
  let cancelling = $state(false);
  let stop = () => {};

  const clip = $derived(round?.clips[index]);
  /** What one of the round's clips is called: of a photo it is a part. */
  const noun = $derived(round?.media === 'photo' ? 'Part' : 'Clip');
  const left = $derived(round ? unmarked(round, draft) : 0);
  const unplayable = $derived(
    round?.clips.flatMap((c, i) =>
      c.outputs.filter((o) => broken[o.id]).map((o) => `${noun.toLowerCase()} ${i + 1}, ${o.label}`)
    ) ?? []
  );

  async function retryOriginals() {
    try {
      round = await api.retryOriginals(id);
      watch();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  function watch() {
    stop();
    // Only a round being rendered or graded changes by itself; stopping there leaves a playing viewer alone.
    stop = poll(async () => {
      try {
        const next = await api.round(id);
        if (next.media === 'photo' && !photoOptionsStore.data) await photoOptionsStore.load();
        if (next.status === 'ready' && round?.status !== 'ready') {
          draft = loadDraft(localStorage, next);
        }
        if (next.status === 'scored') dropDraft(localStorage, id);
        // Otherwise nothing changed: the viewer is not handed a new round each time.
        if (!round || progress(next) !== progress(round)) round = next;
        error = '';
        return isPending(next);
      } catch (err) {
        error = errorText(err);
        return isPending(round);
      }
    }, 3000);
  }

  async function cancel() {
    cancelling = false;
    try {
      round = await api.cancelRound(id);
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  async function save() {
    if (!round) return;
    confirming = false;
    saving = true;
    try {
      round = await api.saveScores(id, toScores(round, draft));
      dropDraft(localStorage, id);
      toast.success('Scores saved. The models are revealed.');
      if (isPending(round)) watch();
    } catch (err) {
      toast.error(errorText(err));
      // Scored in another tab, for example: show the round as it is now.
      if (err instanceof ApiError && err.status === 409) watch();
    } finally {
      saving = false;
    }
  }

  onMount(() => {
    watch();
    api.engines().then(
      (list) => (engines = list),
      (err: unknown) => toast.error(errorText(err))
    );
    return () => stop();
  });
</script>

{#if error}<ErrorState message={error} onretry={watch} />{/if}

{#if round}
  <PageHeader
    title={round.name}
    description="{kindLabel(round.source_kind)}, {round.scale
      ? `${round.scale}x`
      : `${round.height}p`}{round.held_out ? `, held-out ${noun.toLowerCase()}s` : ''}"
  >
    {#snippet actions()}
      <a href={resolve('/judge')} class="btn">All rounds and results</a>
    {/snippet}
  </PageHeader>

  {#if round.status !== 'ready' && round.status !== 'scored'}
    <RoundProgress {round} oncancel={() => (cancelling = true)} />
  {:else if clip}
    <div class="space-y-4">
      {#if round.clips.length > 1}
        <div class="flex flex-wrap gap-1" role="group" aria-label={noun}>
          {#each round.clips as c, i (c.id)}
            <button
              type="button"
              class="btn-sm {i === index ? 'btn-primary' : ''}"
              aria-pressed={i === index}
              onclick={() => (index = i)}
            >
              {noun}
              {i + 1}
            </button>
          {/each}
        </div>
      {/if}
      <p class="text-body break-words text-fg-2">
        {clipText(clip)}
      </p>
      {#key clip.id}
        <SyncedViewer label="Blind viewer" media={round.media} {clip} bind:broken />
      {/key}
      {#if clip.original.status === 'queued'}
        <p class="text-body text-fg-2" role="status">
          The original is being made. It appears in the viewer by itself.
        </p>
      {:else if clip.original.status === 'failed'}
        <div class="flex flex-wrap items-center gap-3">
          <p class="text-body text-fg-2" role="status">
            The original could not be made, so there is nothing to compare with.
          </p>
          <button type="button" class="btn-sm" onclick={retryOriginals}>
            Make the original again
          </button>
        </div>
      {/if}
      <ScoreSheet
        {clip}
        photo={round.media === 'photo'}
        bind:draft
        {engines}
        scored={round.status === 'scored'}
        ondraft={() => saveDraft(localStorage, id, $state.snapshot(draft))}
      />
      {#if round.status === 'scored'}
        <p class="text-body text-fg-2" role="status">{gradeNote(round)}</p>
        <ChooseProfile {round} {engines} />
      {/if}
      {#if round.status === 'ready'}
        <div class="flex flex-wrap items-center gap-3">
          <button
            type="button"
            class="btn btn-primary"
            disabled={left > 0 || unplayable.length > 0 || saving}
            onclick={() => (confirming = true)}
          >
            Save scores and reveal
          </button>
          {#if left}<p class="text-body text-fg-2">
              {left} outputs still need a rank{round.media === 'photo' ? ' or an answer' : ''}.
            </p>{/if}
          {#if unplayable.length}
            <p class="text-body text-danger-text" role="status">
              {round.media === 'photo' ? 'Not shown' : 'Not playable'}, load again before you save: {unplayable.join(
                '; '
              )}
            </p>
          {/if}
        </div>
      {/if}
    </div>
  {/if}
{:else if !error}
  <Skeleton />
{/if}

{#if cancelling}
  <ConfirmDialog
    title="Cancel the round?"
    message="Rendering stops, and what was rendered so far is deleted."
    confirmLabel="Cancel the round"
    onconfirm={cancel}
    oncancel={() => (cancelling = false)}
  />
{/if}

{#if confirming}
  <ConfirmDialog
    title="Save scores?"
    message="The scores cannot be changed once the model names are shown."
    confirmLabel="Save and reveal"
    onconfirm={save}
    oncancel={() => (confirming = false)}
  />
{/if}
