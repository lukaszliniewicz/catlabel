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
const HISTORY_LIMIT = 50;
const PAUSE_MS = 400;

const snapshot = state => Object.fromEntries(DOCUMENT_KEYS.map(key => [key, state[key]]));
const isSameDocument = (left, right) => DOCUMENT_KEYS.every(key => left[key] === right[key]);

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
      const past = state.history.slice(0, state.historyIndex + 1);
      const history = [...(past.length ? past : [baseline]), snapshot(state)].slice(-HISTORY_LIMIT);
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
