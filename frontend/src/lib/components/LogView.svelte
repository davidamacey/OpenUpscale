<script lang="ts">
  let { text }: { text: string } = $props();

  // Follows new lines, unless the reader has scrolled up.
  function tail(value: string) {
    return (node: HTMLElement) => {
      const atEnd = node.scrollHeight - node.scrollTop - node.clientHeight < 40;
      node.textContent = value;
      if (atEnd) node.scrollTop = node.scrollHeight;
    };
  }
</script>

<pre
  class="max-h-72 overflow-auto rounded-control bg-surface-0 p-3 text-meta whitespace-pre-wrap"
  {@attach tail(text)}></pre>
