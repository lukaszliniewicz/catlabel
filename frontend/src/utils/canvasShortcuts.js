export const IS_MAC = /Mac|iPhone|iPad/.test(globalThis.navigator?.platform ?? '');
/** The key that goes with a letter, as this computer's keyboard shows it. */
export const CTRL = IS_MAC ? '⌘' : 'Ctrl+';

/** Name the letter that is pressed together with Ctrl or Cmd, also on a Cyrillic or Greek keyboard. */
export function shortcutLetter({ key, code, ctrlKey, metaKey, altKey }) {
  if (!(ctrlKey || metaKey) || altKey) return '';
  const isLatin = key.charCodeAt(0) < 128;
  return (isLatin ? key : code?.match(/^Key([A-Z])$/)?.[1] ?? '').toLowerCase();
}

export function ignoreCanvasShortcut(event) {
  if (document.querySelector('[aria-modal="true"]')) return true;
  const target = event.target;
  if (!(target instanceof Element)) return false;
  if (target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"], [role="dialog"], [role="treeitem"], [role="tab"], [role="listbox"], [inert]')) return true;
  return (event.code === 'Space' || event.key.startsWith('Arrow')) && Boolean(target.closest('button, a[href], [role="button"]'));
}
