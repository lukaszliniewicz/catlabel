// View selection, zoom and active page are deliberately not document edits.
const DOCUMENT_KEYS = [
  'items', 'pageLayouts', 'batchRecords', 'printCopies', 'canvasWidth',
  'canvasHeight', 'currentDpi', 'canvasBorder', 'canvasBorderThickness',
  'isRotated', 'splitMode'
];

export const documentSnapshot = (state) => Object.fromEntries(
  DOCUMENT_KEYS.map(key => [key, state[key]])
);

// A design that was only measured again is still the same one, also for a save that began before.
const measuredFrom = new WeakMap();
const original = (value) => measuredFrom.get(value) ?? value;

export const withDocumentLifecycle = (config) => (set, get, api) => {
  let baseline;
  const update = (args, replace, options = {}) => {
    const previous = get();
    const patch = typeof args === 'function' ? args(previous) : args;
    if (!patch || patch === previous) return;
    const next = replace ? patch : { ...previous, ...patch };
    const changed = DOCUMENT_KEYS.some(key => previous[key] !== next[key]);
    const replacement = options.document === 'replace' || replace;
    const detached = options.document === 'detach';
    if (detached) baseline = null;
    const isRemeasured = options.document === 'remeasured';
    if (isRemeasured) {
      for (const key of ['items', 'pageLayouts']) {
        if (previous[key] !== next[key]) measuredFrom.set(next[key], original(previous[key]));
      }
    }
    if (replacement) baseline = documentSnapshot(next);
    if (options.savedDocument) baseline = options.savedDocument;
    if (options.dirty) baseline = null;
    const dirty = !baseline || DOCUMENT_KEYS.some(key => original(baseline[key]) !== original(next[key]));
    const sessionChanged = replacement || detached;
    const isCompared = sessionChanged || options.savedDocument || options.dirty
      || (changed && next.saveStatus !== 'saving');
    const saveStatus = isCompared ? (dirty ? 'dirty' : 'saved') : next.saveStatus;
    set({ ...patch,
      documentSessionId: (previous.documentSessionId || 0) + Number(sessionChanged),
      documentRevision: (previous.documentRevision || 0) + Number((changed && !isRemeasured) || sessionChanged),
      isDocumentDirty: dirty,
      saveStatus
    }, replace);
  };
  api.setState = update;
  const state = { documentSessionId: 0, documentRevision: 0,
    isDocumentDirty: false, saveStatus: 'saved', ...config(update, get, api) };
  baseline = documentSnapshot(state);
  return state;
};
