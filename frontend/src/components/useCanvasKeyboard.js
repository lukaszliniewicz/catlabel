import { useEffect, useState } from 'react';
import { useStore } from '../store';
import { getPageItems } from '../utils/canvasPages';
import { ignoreCanvasShortcut, shortcutLetter } from '../utils/canvasShortcuts';

const ARROWS = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] };

/** Find what a key does to the design, or nothing if the browser should handle it. */
const shortcut = event => {
  const state = useStore.getState();
  const hasSelection = state.selectedIds.length > 0;
  // Text that is marked on the page is what Ctrl+C should copy.
  const canCopy = hasSelection && !window.getSelection()?.toString();
  const letters = {
    z: event.shiftKey ? state.redo : state.undo,
    y: state.redo,
    a: () => state.selectItems(getPageItems(state.items, state.currentPage).map(({ id }) => id)),
    c: canCopy && state.copySelected,
    x: canCopy && (() => { state.copySelected(); state.deleteSelectedItems(); }),
    v: state.clipboard.items.length > 0 && state.paste,
    d: hasSelection && state.duplicateSelected
  };
  const letter = shortcutLetter(event);
  if (letter) return letters[letter];
  if (!hasSelection || event.ctrlKey || event.metaKey || event.altKey) return undefined;
  if (event.key === 'Escape') return () => state.selectItem(null);
  if (event.key === 'Delete' || event.key === 'Backspace') return state.deleteSelectedItems;
  const arrow = ARROWS[event.key];
  const step = event.shiftKey ? 10 : 1;
  return arrow && (() => state.moveSelectedItems(arrow[0] * step, arrow[1] * step));
};

export default function useCanvasKeyboard() {
  const [isPanning, setIsPanning] = useState(false);
  useEffect(() => {
    const keyDown = event => {
      if (event.defaultPrevented || ignoreCanvasShortcut(event)) return;
      if (event.code === 'Space') { event.preventDefault(); setIsPanning(true); return; }
      const run = shortcut(event);
      if (!run) return;
      event.preventDefault();
      run();
    };
    const keyUp = event => { if (event.code === 'Space') setIsPanning(false); };
    const stopPan = () => setIsPanning(false);
    const visibility = () => { if (document.hidden) stopPan(); };
    window.addEventListener('keydown', keyDown); window.addEventListener('keyup', keyUp);
    window.addEventListener('blur', stopPan); document.addEventListener('visibilitychange', visibility);
    return () => {
      window.removeEventListener('keydown', keyDown); window.removeEventListener('keyup', keyUp);
      window.removeEventListener('blur', stopPan); document.removeEventListener('visibilitychange', visibility);
    };
  }, []);
  return isPanning;
}
