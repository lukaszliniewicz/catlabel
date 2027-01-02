import React, { useCallback, useEffect, useState } from 'react';
import { useStore } from '../store';
import { serializeCanvasDocument } from '../domain/document';
import { newId } from '../utils/newId';
import ConfirmActionDialog from './ConfirmActionDialog';

// Every visit keeps its draft under a key of its own, which begins like this.
const DRAFT_KEY = 'catlabel_document_draft_v1';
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

/** List what earlier visits and other tabs left behind, the newest first. */
const readDrafts = () => {
  try {
    return Object.keys(localStorage).filter(key => key.startsWith(DRAFT_KEY))
      .map(key => { const raw = localStorage.getItem(key); return { ...parseDraft(raw), key, raw }; })
      .sort((a, b) => String(b.updated_at ?? '').localeCompare(String(a.updated_at ?? '')));
  } catch { return []; }
};

/** Remove a draft, unless the tab that it belongs to has stored newer edits. Return whether it is gone. */
const removeDraft = ({ key, raw }) => {
  try {
    if (localStorage.getItem(key) !== raw) return false;
    localStorage.removeItem(key);
    return true;
  } catch { return false; /* It is offered again on the next visit. */ }
};

const describe = draft => {
  if (draft.invalid) return 'Unsaved work was kept in this browser, but it cannot be read.';
  const saved = new Date(draft.updated_at);
  const when = Number.isNaN(saved.getTime()) ? '' : ` from ${saved.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}`;
  return `Unsaved work${when} was kept in this browser. Recovering opens it as a new design.`;
};

/** Keep unsaved work in the browser and offer what an earlier visit left behind. */
export default function DocumentRecovery() {
  const [drafts, setDrafts] = useState(readDrafts);
  const [ownKey] = useState(() => `${DRAFT_KEY}:${newId()}`);
  const draft = drafts[0];
  const [failure, setFailure] = useState(null);
  const [notice, setNotice] = useState('');
  const [confirmation, setConfirmation] = useState(null);

  const persist = useCallback(() => {
    const state = useStore.getState();
    try {
      if (state.isDocumentDirty) {
        const value = JSON.stringify({ draft_schema: 1, project_id: state.currentProjectId,
          project_revision: state.currentProjectRevision, updated_at: new Date().toISOString(),
          canvas_state: serializeCanvasDocument(state) });
        if (value.length > MAX_DRAFT_CHARACTERS) throw new Error('This design is too large to keep a copy in the browser. Save it to keep your changes.');
        localStorage.setItem(ownKey, value);
      } else {
        localStorage.removeItem(ownKey);
      }
      setFailure(null);
      return true;
    } catch (error) {
      const message = error.message || 'The browser cannot keep a copy of unsaved work. Save the design to keep your changes.';
      setFailure(previous => previous?.message === message ? previous : { message, isDismissed: false });
      return false;
    }
  }, [ownKey]);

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
    removeDraft(draft);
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
    const wasRemoved = removeDraft(draft); // First, as there may be no room for two copies.
    if (!persist() && wasRemoved) localStorage.setItem(draft.key, draft.raw);
    offerNext();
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
