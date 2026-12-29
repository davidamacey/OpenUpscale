<!-- Asks before an upload is deleted, and whether its results go too. -->
<script lang="ts">
  import Modal from '../Modal.svelte';
  import { errorText } from '#lib/api/client.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { UploadSet } from '#lib/api/types.js';

  let {
    set,
    onremove,
    onclose,
  }: {
    set: UploadSet;
    onremove: (set: UploadSet, results: boolean) => Promise<void>;
    onclose: () => void;
  } = $props();

  let results = $state(false);
  let busy = $state(false);
  let error = $state('');

  async function remove() {
    busy = true;
    error = '';
    try {
      await onremove(set, results);
      toast.success(`Deleted ${set.name}`);
      onclose();
    } catch (err) {
      error = errorText(err);
    } finally {
      busy = false;
    }
  }
</script>

<Modal title="Delete {set.name}?" {onclose}>
  <p class="text-body text-fg-2">
    The files that were uploaded are deleted from this machine. Those you uploaded them from stay as
    they are.
  </p>
  <label class="mt-3 flex min-h-11 items-center gap-2 text-body">
    <input type="checkbox" class="size-5" bind:checked={results} />
    Also delete the finished files made from them
  </label>
  {#if error}<p class="mt-2 text-body text-danger-text" role="alert">{error}</p>{/if}
  <div class="mt-4 flex justify-end gap-2">
    <button type="button" class="btn" onclick={onclose}>Cancel</button>
    <button type="button" class="btn btn-danger" disabled={busy} onclick={remove}>Delete</button>
  </div>
</Modal>
