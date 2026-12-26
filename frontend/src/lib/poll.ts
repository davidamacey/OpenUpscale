/**
 * Runs `tick` now, then again `ms` after it finishes for as long as it answers true. Calls never
 * overlap. Returns a stop function.
 */
export function poll(tick: () => Promise<boolean>, ms: number): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  const run = async () => {
    const again = await tick().catch(() => true);
    if (!stopped && again) timer = setTimeout(run, ms);
  };
  void run();
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
