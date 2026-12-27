/** Keys belong to an open dialog: the shortcuts of the page behind it stay quiet. */
export const dialogOpen = (): boolean => document.querySelector('dialog[open]') !== null;
