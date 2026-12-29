export interface Size {
  width: number;
  height: number;
}

/** Null for what has no picture. */
export const sizeOf = (width: number, height: number): Size | null =>
  width && height ? { width, height } : null;
