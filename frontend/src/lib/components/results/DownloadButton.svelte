<!-- Saves a finished file, or says why it cannot be had: a browser would only call the download failed. -->
<script lang="ts">
  import Icon from '../ui/Icon.svelte';
  import { errorText } from '#lib/api/client.js';
  import { toast } from '#lib/stores/toast.svelte.js';

  let {
    url,
    label = 'Download',
    small = false,
    ask,
  }: {
    url: string;
    label?: string;
    small?: boolean;
    /** Fails when there is nothing to download now. Its answer is told to people. */
    ask: () => Promise<string | void>;
  } = $props();

  let busy = $state(false);

  async function save() {
    busy = true;
    try {
      const note = await ask();
      const link = document.createElement('a');
      link.href = url;
      link.download = '';
      link.click();
      if (note) toast.success(note);
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      busy = false;
    }
  }
</script>

<button type="button" class={small ? 'btn-sm' : 'btn'} disabled={busy} onclick={save}>
  <Icon name="download" size={small ? 14 : 16} />
  {label}
</button>
