import { limitZoom } from '../../domain/zoom';
import { readPreferences, storePreferences } from '../../utils/preferences';

const readOnboardingComplete = () => {
  try { return typeof window !== 'undefined' && localStorage.getItem('catlabel_onboarding_completed_v1') === '1'; }
  catch { return false; }
};
/** Three widths of window: a panel on each side of the label, one of them over it, or both below it. */
const LAYOUTS = [['small', '(max-width: 899.98px)'], ['medium', '(max-width: 1279.98px)']];
const readLayout = () => LAYOUTS.find(([, query]) => globalThis.matchMedia?.(query).matches)?.[0] ?? 'wide';
export const watchLayout = onChange => {
  const queries = LAYOUTS.map(([, query]) => window.matchMedia(query));
  const report = () => onChange(readLayout());
  report();
  queries.forEach(query => query.addEventListener('change', report));
  return () => queries.forEach(query => query.removeEventListener('change', report));
};
const initialLayout = readLayout();

export const createUiSlice = (set, get) => ({
  onboardingComplete: readOnboardingComplete(),
  completeOnboarding: () => {
    let apiError = '';
    try { localStorage.setItem('catlabel_onboarding_completed_v1', '1'); }
    catch { apiError = 'Setup is complete for this session. Browser storage is unavailable, so the welcome screen may return after restart.'; }
    set({ onboardingComplete: true, ...(apiError ? { apiError } : {}) });
  },
  /** The chosen zoom, or null to show the whole label. */
  zoomScale: null,
  viewSize: { width: 0, height: 0 },
  setViewSize: (width, height) => set(state => state.viewSize.width === width && state.viewSize.height === height ? state : { viewSize: { width, height } }),
  /** Counts the requests to bring the selection into view on the canvas. */
  revealCount: 0,
  revealSelection: () => set(state => ({ revealCount: state.revealCount + 1 })),
  showAiConfig: false,
  setShowAiConfig: (val) => set({ showAiConfig: val }),
  apiError: '',
  clearApiError: () => set({ apiError: '' }),
  setZoomScale: (scale) => set({ zoomScale: scale === null ? null : limitZoom(scale) }),
  layout: initialLayout,
  setLayout: layout => set(state => state.layout === layout ? state : {
    layout, leftPanel: layout === 'wide' ? state.dockedPanel : null, isInspectorOpen: false
  }),
  /**
   * Make room for the inspector after something was pressed or added. In a small window a press
   * must not move the label under the finger, and only a new element opens its settings.
   */
  showElementSettings: ({ isNew = false } = {}) => set(state => {
    if (state.layout === 'small') return isNew ? { leftPanel: null, isPrintPanelOpen: false, isInspectorOpen: true } : state;
    return { isPrintPanelOpen: false, ...(state.layout === 'medium' ? { leftPanel: null } : {}) };
  }),
  /** The open panel next to the rail: add, templates, data, projects, assistant or null. */
  leftPanel: initialLayout === 'wide' ? readPreferences().dockedPanel : null,
  setLeftPanel: panel => {
    if (get().layout !== 'wide') {
      set({ leftPanel: panel, ...(panel ? { isPrintPanelOpen: false, isInspectorOpen: false } : {}) });
    } else {
      // In a wide window the panel has a place of its own and stays as it was left.
      set({ leftPanel: panel, dockedPanel: panel });
      storePreferences(get());
    }
  },
  /** Elsewhere the panel makes room for the label once it has done its work, unless another one is open by then. */
  finishLeftPanel: panel => set(state => state.layout === 'wide' || state.leftPanel !== panel ? state : { leftPanel: null }),
  openFolders: [],
  setFolderOpen: (id, isOpen) => set(state => ({
    openFolders: isOpen ? [...new Set([...state.openFolders, id])] : state.openFolders.filter(folder => folder !== id)
  })),
  isPrintPanelOpen: false,
  setPrintPanelOpen: open => set(state => ({ isPrintPanelOpen: open,
    ...(open && state.layout !== 'wide' ? { leftPanel: null, isInspectorOpen: false } : {}) })),
  /** Only a small window has to open it. Elsewhere the inspector is always there. */
  isInspectorOpen: false,
  toggleInspector: () => set(state => ({ isInspectorOpen: !state.isInspectorOpen, leftPanel: null, isPrintPanelOpen: false })),
  aiMessages: [{ role: 'assistant', content: 'Hi! I am the CatLabel assistant. Tell me what kind of label you want to design, and I will generate it for you!' }],
  aiInput: '',
  aiConvId: null,
  aiSessionVersion: 0,
  aiSessionUsage: { tokens: 0, promptTokens: 0, completionTokens: 0, cost: 0 },
  setAiInput: (input) => set({ aiInput: input }),
  setAiConvId: (id) => set({ aiConvId: id }),
  setAiMessages: (messagesOrUpdater) => set((state) => ({
    aiMessages: typeof messagesOrUpdater === 'function'
      ? messagesOrUpdater(state.aiMessages)
      : messagesOrUpdater
  })),
  setAiSessionUsage: (usageOrUpdater) => set((state) => ({
    aiSessionUsage: typeof usageOrUpdater === 'function'
      ? usageOrUpdater(state.aiSessionUsage)
      : usageOrUpdater
  })),
  aiMode: 'live',
  setAiMode: (val) => set({ aiMode: val }),
  aiExternalIntent: '',
  setAiExternalIntent: (val) => set({ aiExternalIntent: val }),
  aiExternalPrompt: '',
  aiExternalPromptContext: null,
  setAiExternalPrompt: (val, context = null) => set({ aiExternalPrompt: val, aiExternalPromptContext: context }),
  aiExternalResponse: '',
  setAiExternalResponse: (val) => set({ aiExternalResponse: val }),
  aiExternalError: '',
  setAiExternalError: (val) => set({ aiExternalError: val }),
  aiExternalNotice: '',
  setAiExternalNotice: (val) => set({ aiExternalNotice: val }),
  aiExternalResults: [],
  setAiExternalResults: (val) => set({ aiExternalResults: val }),
  resetAiChat: () => set(state => ({
    aiSessionVersion: state.aiSessionVersion + 1,
    aiMessages: [{ role: 'assistant', content: 'Hi! I am the CatLabel assistant. Tell me what kind of label you want to design, and I will generate it for you!' }],
    aiInput: '',
    aiConvId: null,
    aiSessionUsage: { tokens: 0, promptTokens: 0, completionTokens: 0, cost: 0 },
    aiExternalIntent: '',
    aiExternalPrompt: '',
    aiExternalPromptContext: null,
    aiExternalResponse: '',
    aiExternalError: '',
    aiExternalNotice: '',
    aiExternalResults: []
  }))
});
