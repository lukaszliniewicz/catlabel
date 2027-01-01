import React, { useEffect, useId, useState } from 'react';
import { createPortal } from 'react-dom';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../store';
import { shortcutLetter } from '../utils/canvasShortcuts';
import { useDialogAccessibility } from '../utils/useDialogAccessibility';

const describeState = ({ saveStatus, isDocumentDirty, currentProjectId }) => {
  if (saveStatus === 'saving') return 'Saving…';
  if (saveStatus === 'failed') return 'Not saved. Your edits are still here.';
  if (isDocumentDirty) return 'Unsaved changes';
  return currentProjectId == null ? '' : 'Saved';
};

function NameDialog({ onClose }) {
  const id = useId();
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const isSaving = useStore(state => state.saveStatus === 'saving');
  const ref = useDialogAccessibility(isSaving ? null : onClose);
  const save = async event => {
    event.preventDefault();
    const { saveProject, clearApiError } = useStore.getState();
    if (await saveProject(name.trim())) { onClose(); return; }
    setError(useStore.getState().apiError || 'The design could not be saved.');
    clearApiError();
  };
  return createPortal(<div className="fixed inset-0 z-10000 flex items-center justify-center bg-black/60 p-4">
    <form ref={ref} role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} tabIndex={-1} onSubmit={save}
      className="w-full max-w-md rounded-lg border border-neutral-300 bg-white p-6 text-neutral-900 shadow-xl dark:border-neutral-700 dark:bg-neutral-950 dark:text-white">
      <h2 id={`${id}-title`} className="text-xl font-semibold">Save design</h2>
      <label htmlFor={`${id}-name`} className="mt-4 block text-sm">Name</label>
      <input id={`${id}-name`} data-dialog-initial-focus maxLength={200} value={name} onChange={event => setName(event.target.value)}
        className="mt-1 min-h-11 w-full border border-neutral-500 bg-transparent px-3" />
      {error && <p role="alert" className="mt-3 text-sm text-red-800 dark:text-red-300">{error}</p>}
      <div className="mt-6 flex flex-wrap justify-end gap-3">
        <button type="button" disabled={isSaving} onClick={onClose} className="min-h-11 border border-neutral-500 px-4 text-sm disabled:opacity-50">Cancel</button>
        <button type="submit" disabled={isSaving || !name.trim()} className="min-h-11 bg-blue-700 px-4 text-sm font-semibold text-white disabled:opacity-50">{isSaving ? 'Saving…' : 'Save'}</button>
      </div>
    </form>
  </div>, document.body);
}

/** Name the open design, show whether it is saved, and save it. */
export default function DocumentHeader() {
  const [isNaming, setIsNaming] = useState(false);
  const { projectId, name, message, canSave } = useStore(useShallow(state => ({
    projectId: state.currentProjectId,
    name: state.projects.find(project => project.id === state.currentProjectId)?.name,
    message: describeState(state),
    canSave: state.saveStatus !== 'saving' && (state.isDocumentDirty || state.currentProjectId == null)
  })));
  const save = () => {
    const state = useStore.getState();
    if (state.currentProjectId == null) setIsNaming(true);
    else if (state.isDocumentDirty) state.updateProject(state.currentProjectId);
  };

  useEffect(() => {
    const keyDown = event => {
      if (shortcutLetter(event) !== 's' || event.shiftKey) return;
      event.preventDefault(); // Never offer to save the web page instead.
      if (!event.repeat && !document.querySelector('[aria-modal="true"]')) save();
    };
    window.addEventListener('keydown', keyDown);
    return () => window.removeEventListener('keydown', keyDown);
  }, []);

  return <header className="flex min-h-11 shrink-0 items-center gap-3 border-b border-neutral-200 bg-white px-4 py-1 text-sm dark:border-neutral-800 dark:bg-neutral-950">
    <h2 className="min-w-0 truncate font-semibold" title={name}>{projectId == null ? 'Untitled design' : name || 'Saved design'}</h2>
    <p role="status" className="min-w-0 flex-1 truncate text-neutral-600 dark:text-neutral-400">{message}</p>
    <button type="button" disabled={!canSave} onClick={save} title="Save (Ctrl+S)"
      className="min-h-9 shrink-0 border border-neutral-500 px-4 font-medium hover:bg-neutral-100 disabled:opacity-50 dark:hover:bg-neutral-800">Save</button>
    {isNaming && <NameDialog onClose={() => setIsNaming(false)} />}
  </header>;
}
