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

/** Move work left by an earlier visit aside, so that autosave can use its place. */
const takeDraft = () => {
  let raw = null;
  try {
    raw = localStorage.getItem(DRAFT_KEY);
    if (raw) {
      localStorage.removeItem(RECOVERY_KEY);
      localStorage.setItem(RECOVERY_KEY, raw);
      localStorage.removeItem(DRAFT_KEY);
    } else raw = localStorage.getItem(RECOVERY_KEY);
  } catch { /* Without storage, offer what was read. Autosave reports the problem. */ }
  return raw ? parseDraft(raw) : null;
};

const describe = draft => {
  if (draft.invalid) return 'Unsaved work was kept in this browser, but it cannot be read.';
  const saved = new Date(draft.updated_at);
  const when = Number.isNaN(saved.getTime()) ? '' : ` from ${saved.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}`;
  return `Unsaved work${when} was kept in this browser. Recovering opens it as a new design.`;
};

/** Keep unsaved work in the browser and offer what an earlier visit left behind. */
export default function DocumentRecovery() {
  const [draft, setDraft] = useState(takeDraft);
  const [failure, setFailure] = useState(null);
  const [notice, setNotice] = useState('');
  const [confirmation, setConfirmation] = useState(null);
  // Another tab may have stored the draft, so remove only what this one wrote.
  const isOwnDraft = useRef(false);

  const persist = useCallback(() => {
    const state = useStore.getState();
    try {
      if (state.isDocumentDirty) {
        const value = JSON.stringify({ draft_schema: 1, project_id: state.currentProjectId,
          project_revision: state.currentProjectRevision, updated_at: new Date().toISOString(),
          canvas_state: serializeCanvasDocument(state) });
        if (value.length > MAX_DRAFT_CHARACTERS) throw new Error('This design is too large to keep a copy in the browser. Save it to keep your changes.');
        localStorage.setItem(DRAFT_KEY, value);
        isOwnDraft.current = true;
      } else if (isOwnDraft.current) {
        localStorage.removeItem(DRAFT_KEY);
        isOwnDraft.current = false;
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

  const discard = () => {
    try { localStorage.removeItem(RECOVERY_KEY); } catch { /* It is offered again on the next visit. */ }
    setDraft(null);
    setNotice('');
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
    else setDraft(null);
  };

  const isFailing = failure && !failure.isDismissed;
  return <>
    {(draft || isFailing) && <div className="shrink-0 space-y-2 border-b border-amber-400 bg-amber-50 px-4 py-2 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-50">
      {draft && <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 basis-64">{describe(draft)} {notice}</p>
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
