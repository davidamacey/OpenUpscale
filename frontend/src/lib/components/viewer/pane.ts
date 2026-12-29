import type { Size } from '#lib/viewer/size.js';

/** What the viewer tells a pane, whatever the pane shows. */
export interface PaneProps {
  label: string;
  url: string | null;
  ratio: number;
  stacked: boolean;
  active: boolean;
  transform: string;
  zoomed: boolean;
  failed: boolean;
  /** The part of the pane, as fractions of its width, that a wipe leaves to this one. */
  clip?: { from: number; to: number };
  /** One pixel of the source on one of the screen, instead of filling the pane. */
  truePixels?: boolean;
  showSize?: boolean;
  onvideo?: (video: HTMLVideoElement) => void;
  /** With its size, when it has a picture. */
  onloaded: (size: Size | null) => void;
  onerror: () => void;
  onretry: () => void;
  onzoom: (factor: number, x: number, y: number) => void;
  onpan: (dx: number, dy: number) => void;
}
