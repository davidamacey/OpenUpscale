<!-- Cancels what is left of a batch, after asking. -->
<script lang="ts">
  import ConfirmDialog from '../ConfirmDialog.svelte';
  import { api } from '#lib/api/index.js';
  import { errorText } from '#lib/api/client.js';
  import { toast } from '#lib/stores/toast.svelte.js';
  import type { Batch } from '#lib/api/types.js';

  let {
    batch,
    oncancelled,
    onclose,
  }: { batch: Batch; oncancelled: () => void; onclose: () => void } = $props();

  async function cancel() {
    const { id } = batch;
    onclose();
    try {
      await api.cancelBatch(id);
    } catch (err) {
      toast.error(errorText(err));
    }
    oncancelled();
  }
</script>

<ConfirmDialog
  title="Cancel {batch.label}?"
  message="{batch.queued} waiting and {batch.running} running are cancelled. Finished files stay."
  confirmLabel="Cancel them"
  cancelLabel="Keep them"
  onconfirm={cancel}
  oncancel={onclose}
/>
