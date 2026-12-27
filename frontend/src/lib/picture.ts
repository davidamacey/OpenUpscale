const MAX_TRIES = 5;

/**
 * An `<img>` does not say why it failed. Asks once more: how many milliseconds to wait before trying again when
 * the server is busy making pictures, or null when there is no picture.
 */
export async function retryDelay(src: string, tries: number): Promise<number | null> {
  if (tries >= MAX_TRIES) return null;
  try {
    const answer = await fetch(src);
    // The picture is there by now, and in the browser's cache.
    if (answer.ok) return 0;
    if (answer.status !== 503) return null;
    // Longer each time, and not all pictures of a page at the same moment.
    const wait = Number(answer.headers.get('Retry-After')) || 5;
    return wait * 1000 * (tries + Math.random());
  } catch {
    return null;
  }
}
