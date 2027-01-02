import { create } from 'zustand';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../store';

/** What a reply belongs to. If any of it changes, the reply must not be applied. */
const snapshot = state => ({
  documentSessionId: state.documentSessionId, documentRevision: state.documentRevision,
  currentPage: state.currentPage, aiConvId: state.aiConvId, aiSessionVersion: state.aiSessionVersion,
  aiMode: state.aiMode, selectedPrinter: state.selectedPrinter, selectedPrinterInfo: state.selectedPrinterInfo,
  // "Save as" makes the design another project. The first save of a new design changes nothing for the reply.
  ...(state.currentProjectId == null ? {} : { currentProjectId: state.currentProjectId })
});
const matches = (state, expected) => Object.keys(expected).every(key => state[key] === expected[key]);

/**
 * The one request of the assistant. It lives outside the panel, so that selecting an element or
 * closing the panel does not stop it.
 */
export const useAiRequest = create(() => ({ busyKind: null, notice: '', cancel }));
const setBusyKind = busyKind => useAiRequest.setState({ busyKind });
const setNotice = notice => useAiRequest.setState({ notice });
let active = null, scheduled = null;

function cancel(message = 'Request cancelled. Projects that the assistant already saved stay saved.') {
  const task = active;
  active = null;
  if (task) { task.controller.abort(new Error(message)); setBusyKind(null); setNotice(message); }
  if (scheduled) { clearTimeout(scheduled.timer); scheduled = null; }
}
useStore.subscribe(state => {
  const expected = active?.expected || scheduled?.expected;
  if (expected && !matches(state, expected)) cancel('The design or conversation changed, so the assistant’s reply will not be applied. Projects that it already saved stay saved.');
});

const isCurrent = task => active === task && !task.controller.signal.aborted && matches(useStore.getState(), task.expected);
const owner = {
  setNotice, cancel, isCurrent,
  begin: kind => {
    if (active) return null;
    active = { kind, expected: snapshot(useStore.getState()), controller: new AbortController() };
    setBusyKind(kind); setNotice('');
    return active;
  },
  isContextCurrent: expected => Boolean(expected) && matches(useStore.getState(), expected),
  finish: task => {
    if (active !== task) return false;
    const accepted = isCurrent(task);
    active = null; setBusyKind(null); return accepted;
  },
  adoptConversation: (task, id) => {
    if (active !== task) return false;
    task.expected.aiConvId = id; useStore.getState().setAiConvId(id); return true;
  },
  schedulePreview: callback => {
    if (scheduled) clearTimeout(scheduled.timer);
    const preview = { expected: snapshot(useStore.getState()), timer: null };
    preview.timer = setTimeout(() => {
      if (scheduled !== preview) return;
      scheduled = null;
      if (matches(useStore.getState(), preview.expected)) callback();
    }, 0);
    scheduled = preview;
  }
};

export default function useAiRequestOwner() {
  const context = useStore(useShallow(snapshot));
  const { busyKind, notice } = useAiRequest();
  return { ...owner, context, busyKind, notice };
}
