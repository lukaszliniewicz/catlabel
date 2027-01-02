import { getPageIndices } from '../utils/canvasPages';

const DOCUMENT_KEYS = [
  'items',
  'canvasWidth',
  'canvasHeight',
  'currentDpi',
  'isRotated',
  'splitMode',
  'canvasBorder',
  'canvasBorderThickness',
  'pageLayouts',
  'batchRecords'
];
// Restored with each step, but never an edit by themselves.
const DETAIL_KEYS = ['chosenPresetId'];
// Restored when undo changes the pages, but never an edit by themselves.
const VIEW_KEYS = ['currentPage', 'selectedPagesForPrint'];
const HISTORY_LIMIT = 50;
const PAUSE_MS = 400;

const snapshot = state => Object.fromEntries([...DOCUMENT_KEYS, ...DETAIL_KEYS, ...VIEW_KEYS].map(key => [key, state[key]]));
const isSameDocument = (left, right) => DOCUMENT_KEYS.every(key => left[key] === right[key]);

const pagesOf = ({ items, pageLayouts }) => getPageIndices({ items, pageLayouts }).join();

/** Return a recorded step, keeping the page in view if the step has the same pages. */
export const restoreStep = (step, state) => {
  if (pagesOf(step) !== pagesOf(state)) return step;
  return { ...step, ...Object.fromEntries(VIEW_KEYS.map(key => [key, state[key]])) };
};

/** Record document edits as undo steps. A pause in editing closes a step. */
export const withHistory = (config) => {
  let timer;
  let beforeEdits = null;

  return (set, get, api) => {
    const commitPending = () => {
      clearTimeout(timer);
      const baseline = beforeEdits;
      beforeEdits = null;
      const state = get();
      if (!baseline || isSameDocument(baseline, state)) return;
      // The baseline equals the step before it, but knows which page was in view last.
      const past = state.history.slice(0, Math.max(0, state.historyIndex));
      const history = [...past, baseline, snapshot(state)].slice(-HISTORY_LIMIT);
      set({ history, historyIndex: history.length - 1, canUndo: true, canRedo: false });
    };

    const historySet = (args, replace, options = {}) => {
      if (options.history === 'reset') {
        const patch = typeof args === 'function' ? args(get()) : args;
        clearTimeout(timer);
        beforeEdits = null;
        set({ ...patch, history: [], historyIndex: -1, canUndo: false, canRedo: false }, replace, options);
        return;
      }
      if (options.history === 'skip') {
        set(args, replace, options);
        return;
      }
      if (options.history === 'travel') {
        // Undo and redo move between finished steps, so finish the current one first.
        commitPending();
        set(args, replace, options);
        return;
      }

      const previous = get();
      set(args, replace, options);
      if (isSameDocument(previous, get())) return;
      beforeEdits ??= snapshot(previous);
      clearTimeout(timer);
      timer = setTimeout(commitPending, PAUSE_MS);
    };

    return config(historySet, get, api);
  };
};
