import React, { useEffect, useState } from 'react';
import { useStore } from '../store';
import { apiFetch } from '../utils/apiClient';
import EditorDrawer from './EditorDrawer';

export default function DocumentStatus({ open = false, onClose, onAttentionChange }) {
  const lastPrintReceipt = useStore(state => state.lastPrintReceipt);
  const isPrinting = useStore(state => state.isPrinting);
  const isPreparing = useStore(state => state.isPreparingForPrint);
  const progress = useStore(state => state.printPreparationProgress);
  const pendingPrintJob = useStore(state => state.pendingPrintJob);
  const onLocalRenderComplete = useStore(state => state.onLocalRenderComplete);
  const projectId = useStore(state => state.currentProjectId);
  const [revisionNotice, setRevisionNotice] = useState(null);
  const externalRevision = revisionNotice?.projectId === projectId ? revisionNotice.revision : null;
  const printMessage = isPreparing ? progress ? `Preparing ${progress.completed} of ${progress.total} labels…` : 'Preparing labels…' : isPrinting ? 'Submitting labels…' : lastPrintReceipt
    ? lastPrintReceipt.status === 'submitted'
      ? `${lastPrintReceipt.submitted} label${lastPrintReceipt.submitted === 1 ? '' : 's'} submitted. Check the physical output; completion is unverified.`
      : 'No labels were submitted.' : '';
  const needsAttention = externalRevision != null;
  useEffect(() => { onAttentionChange?.(needsAttention); }, [needsAttention, onAttentionChange]);

  useEffect(() => {
    if (projectId == null) return undefined;
    let active = true;
    const controller = new AbortController();
    const inspect = async () => {
      try {
        const response = await apiFetch(`/api/projects/${projectId}/revision`, { signal: controller.signal });
        const project = await response.json();
        const current = useStore.getState();
        if (active && current.currentProjectId === projectId && Number.isInteger(project.revision)) {
          setRevisionNotice(project.revision !== current.currentProjectRevision ? { projectId, revision: project.revision } : null);
        }
      } catch { /* Revision polling must not disrupt editing or offline recovery. */ }
    };
    void inspect();
    const interval = window.setInterval(inspect, 15000);
    window.addEventListener('focus', inspect);
    return () => { active = false; controller.abort(); window.clearInterval(interval); window.removeEventListener('focus', inspect); };
  }, [projectId]);


  return <>
    <span role="status" aria-live="polite" className="sr-only">{printMessage}{needsAttention ? ' The saved design changed outside the editor. Open Status for details.' : ''}</span>
    {open && <EditorDrawer label="Status" side="left" width={320} onClose={onClose}>
    <div className="h-full overflow-y-auto p-4 text-xs space-y-5">
    {!printMessage && !needsAttention && <p>Nothing is being printed.</p>}
    {externalRevision != null && <section role="status">
      <h3 className="mb-2 text-sm font-semibold">Saved design changed</h3>
      <p>This saved design changed outside the editor. Your current canvas and undo history have been kept.</p>
      <button type="button" className="mt-2 min-h-10 border border-neutral-400 px-3" onClick={() => useStore.getState().loadProject({ id: projectId })}>Review and reload saved design</button>
    </section>}
    {printMessage && <section><h3 className="mb-2 text-sm font-semibold">Printing</h3><p>{printMessage}</p>
      {isPreparing && <>
        {progress && <progress aria-label="Label rendering progress" max={progress.total} value={progress.completed} className="mt-2 w-full accent-blue-600" />}
        <button type="button" onClick={() => onLocalRenderComplete([], new Error('Print preparation cancelled before submission.'), pendingPrintJob?.id)} className="mt-3 min-h-10 border border-neutral-400 px-3">Cancel preparation</button>
        <p className="mt-2">Nothing has been sent to the printer yet.</p>
      </>}
    </section>}
    </div></EditorDrawer>}
  </>;
}
