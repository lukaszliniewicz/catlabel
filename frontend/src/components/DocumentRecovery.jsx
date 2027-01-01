import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useStore } from '../store';
import { serializeCanvasDocument } from '../domain/document';
import ConfirmActionDialog from './ConfirmActionDialog';

const DRAFT_KEY = 'catlabel_document_draft_v1';
const RECOVERY_KEY = 'catlabel_document_recovery_v1';
const MAX_DRAFT_CHARACTERS = 1_500_000;
const BUTTON = 'min-h-9 border border-neutral-500 px-3 text-sm hover:bg-amber-100 dark:hover:bg-amber-900';

const parseDraft = raw => {
  try {
    const draft = raw.length > MAX_DRAFT_CHARACTERS ? null : JSON.parse(raw);
    const canvas = draft?.canvas_state;
    const isUsable = draft?.draft_schema === 1 && canvas?.document_version === 1
      && Array.isArray(canvas.items) && Array.isArray(canvas.pageLayouts);
    return isUsable ? draft : { invalid: true };
  } catch { return { invalid: true }; }
};

const readWaiting = () => {
  try {
    const waiting = JSON.parse(localStorage.getItem(RECOVERY_KEY));
    return Array.isArray(waiting) ? waiting : [];
  } catch { return []; }
};
const storeWaiting = waiting => {
  if (waiting.length) localStorage.setItem(RECOVERY_KEY, JSON.stringify(waiting));
  else localStorage.removeItem(RECOVERY_KEY);
};

/** Move work left by an earlier visit to the others that wait, so that autosave can use its place. */
const takeDrafts = () => {
  let waiting = readWaiting();
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (raw) {
      waiting = [parseDraft(raw), ...waiting];
      localStorage.removeItem(DRAFT_KEY); // First, as there may be no room for two copies.
      storeWaiting(waiting);
    }
  } catch { /* Without storage, offer what was read. Autosave reports the problem. */ }
  return waiting;
};

const describe = draft => {
  if (draft.invalid) return 'Unsaved work was kept in this browser, but it cannot be read.';
  const saved = new Date(draft.updated_at);
  const when = Number.isNaN(saved.getTime()) ? '' : ` from ${saved.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}`;
  return `Unsaved work${when} was kept in this browser. Recovering opens it as a new design.`;
};

/** Keep unsaved work in the browser and offer what an earlier visit left behind. */
export default function DocumentRecovery() {
  const [drafts, setDrafts] = useState(takeDrafts);
  const draft = drafts[0];
  const [failure, setFailure] = useState(null);
  const [notice, setNotice] = useState('');
  const [confirmation, setConfirmation] = useState(null);
  // Another tab may have stored the draft since, so remove only what this one wrote.
  const ownDraft = useRef(null);

  const persist = useCallback(() => {
    const state = useStore.getState();
    try {
      if (state.isDocumentDirty) {
        const value = JSON.stringify({ draft_schema: 1, project_id: state.currentProjectId,
          project_revision: state.currentProjectRevision, updated_at: new Date().toISOString(),
          canvas_state: serializeCanvasDocument(state) });
        if (value.length > MAX_DRAFT_CHARACTERS) throw new Error('This design is too large to keep a copy in the browser. Save it to keep your changes.');
        localStorage.setItem(DRAFT_KEY, value);
        ownDraft.current = value;
      } else if (ownDraft.current) {
        if (localStorage.getItem(DRAFT_KEY) === ownDraft.current) localStorage.removeItem(DRAFT_KEY);
        ownDraft.current = null;
      }
      setFailure(null);
      return true;
    } catch (error) {
      const message = error.message || 'The browser cannot keep a copy of unsaved work. Save the design to keep your changes.';
      setFailure(previous => previous?.message === message ? previous : { message, isDismissed: false });
      return false;
    }
  }, []);

  useEffect(() => {
    let timer;
    const unsubscribe = useStore.subscribe((state, previous) => {
      if (state.documentRevision !== previous.documentRevision
        || state.isDocumentDirty !== previous.isDocumentDirty || state.saveStatus !== previous.saveStatus) {
        clearTimeout(timer);
        timer = setTimeout(persist, 500);
      }
    });
    const beforeUnload = event => {
      persist();
      if (useStore.getState().isDocumentDirty) {
        event.preventDefault();
        event.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', beforeUnload);
    window.addEventListener('pagehide', persist);
    return () => {
      clearTimeout(timer);
      unsubscribe();
      window.removeEventListener('beforeunload', beforeUnload);
      window.removeEventListener('pagehide', persist);
    };
  }, [persist]);

  const offerNext = () => {
    setDrafts(waiting => waiting.slice(1));
    setNotice('');
  };
  const discard = () => {
    // Another tab may have changed the list, so take only this one out of it.
    try { storeWaiting(readWaiting().filter(({ updated_at }) => updated_at !== draft.updated_at)); }
    catch { /* It is offered again on the next visit. */ }
    offerNext();
  };
  const recover = approval => {
    const state = useStore.getState();
    setConfirmation(null);
    if (approval && (state.documentSessionId !== approval.session || state.documentRevision !== approval.revision)) {
      setNotice('The design changed while you were asked, so your edits were kept. Recover again when you are ready.');
      return;
    }
    if (state.isDocumentDirty && !approval) {
      setConfirmation({ session: state.documentSessionId, revision: state.documentRevision });
      return;
    }
    try {
      // Always a new design, so it can never overwrite the one it came from.
      state.hydrateCanvasState(draft.canvas_state, { currentProjectId: null,
        currentProjectRevision: null, resetHistory: true, dirty: true });
    } catch (error) {
      setNotice(error.message || 'The unsaved work could not be opened. Your current design was kept.');
      return;
    }
    if (persist()) discard();
    else offerNext();
  };

  const isFailing = failure && !failure.isDismissed;
  return <>
    {(draft || isFailing) && <div className="shrink-0 space-y-2 border-b border-amber-400 bg-amber-50 px-4 py-2 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-50">
      {draft && <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 basis-64">{describe(draft)}{drafts.length > 1 && ` ${drafts.length - 1} more will be offered after this.`} {notice}</p>
        {!draft.invalid && <button type="button" onClick={() => recover()} className={BUTTON}>Recover</button>}
        <button type="button" onClick={discard} className={BUTTON}>Discard</button>
      </div>}
      {isFailing && <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 basis-64">{failure.message}</p>
        <button type="button" onClick={() => setFailure({ ...failure, isDismissed: true })} className={BUTTON}>Dismiss</button>
      </div>}
    </div>}
    {confirmation && <ConfirmActionDialog title="Replace your unsaved edits?" message="Recovering opens the earlier work in place of the edits you have not saved. Save them first if you want to keep them."
      actionLabel="Replace and recover" cancelLabel="Keep editing" onClose={() => setConfirmation(null)} onConfirm={() => recover(confirmation)} />}
  </>;
}
