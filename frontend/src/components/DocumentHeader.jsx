import React, { useEffect, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../store';
import { shortcutLetter } from '../utils/canvasShortcuts';
import Dialog, { Field } from './Dialog';
import { inputClass, primaryButton, secondaryButton } from './styles';

const describeState = ({ saveStatus, isDocumentDirty, currentProjectId }) => {
  if (saveStatus === 'saving') return 'Saving…';
  if (saveStatus === 'failed') return 'Not saved. Your edits are still here.';
  if (isDocumentDirty) return 'Unsaved changes';
  return currentProjectId == null ? '' : 'Saved';
};

function NameDialog({ onClose }) {
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const isSaving = useStore(state => state.saveStatus === 'saving');
  const save = async () => {
    const { saveProject, clearApiError } = useStore.getState();
    if (await saveProject(name.trim())) { onClose(); return; }
    setError(useStore.getState().apiError || 'The design could not be saved.');
    clearApiError();
  };
  return <Dialog title="Save design" isBusy={isSaving} onClose={onClose} onSubmit={save} footer={<>
    <button type="button" disabled={isSaving} onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" disabled={isSaving || !name.trim()} className={primaryButton}>{isSaving ? 'Saving…' : 'Save'}</button>
  </>}>
    <Field label="Name"><input maxLength={200} value={name} onChange={event => setName(event.target.value)} className={inputClass} /></Field>
    {error && <p role="alert" className="text-sm text-red-800 dark:text-red-300">{error}</p>}
  </Dialog>;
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

  return <div className="flex min-w-0 flex-1 items-center gap-3 text-sm">
    <div className="flex min-w-0 items-center gap-3 max-[900px]:flex-1 max-[900px]:flex-col max-[900px]:items-start max-[900px]:gap-0">
      <h2 className="max-w-full truncate font-semibold" title={name}>{projectId == null ? 'Untitled design' : name || 'Saved design'}</h2>
      <p role="status" className="max-w-full truncate text-neutral-600 empty:hidden dark:text-neutral-400">{message}</p>
    </div>
    <button type="button" disabled={!canSave} onClick={save} title="Save (Ctrl+S)"
      className="min-h-11 shrink-0 border border-neutral-500 px-4 font-medium hover:bg-neutral-100 disabled:opacity-50 dark:hover:bg-neutral-800">Save</button>
    {isNaming && <NameDialog onClose={() => setIsNaming(false)} />}
  </div>;
}
