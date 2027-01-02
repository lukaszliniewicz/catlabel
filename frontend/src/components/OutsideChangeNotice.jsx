import React, { useEffect, useState } from 'react';
import { useStore } from '../store';
import { apiFetch } from '../utils/apiClient';
import { bannerButton, bannerClass } from './styles';

const CHECK_MS = 15_000;

/** Say when somebody else, such as an AI app, has saved the open design. Nothing is replaced unasked. */
export default function OutsideChangeNotice() {
  const projectId = useStore(state => state.currentProjectId);
  const openRevision = useStore(state => state.currentProjectRevision);
  const isSaving = useStore(state => state.saveStatus === 'saving');
  const [found, setFound] = useState(null);
  const [dismissed, setDismissed] = useState(null);

  useEffect(() => {
    if (projectId == null) return undefined;
    const controller = new AbortController();
    const check = async () => {
      try {
        const response = await apiFetch(`/api/projects/${projectId}/revision`, { signal: controller.signal });
        const { revision } = await response.json();
        if (!controller.signal.aborted && Number.isInteger(revision)) setFound({ projectId, revision });
      } catch { /* Try again later. Editing goes on without the server. */ }
    };
    void check();
    const timer = window.setInterval(check, CHECK_MS);
    window.addEventListener('focus', check);
    return () => { controller.abort(); window.clearInterval(timer); window.removeEventListener('focus', check); };
  }, [projectId, openRevision]);

  const isNewer = found?.projectId === projectId && found.revision > openRevision
    && !(dismissed?.projectId === projectId && dismissed.revision === found.revision);
  if (projectId == null || isSaving || !isNewer) return null;
  return <div role="status" className={bannerClass}>
    <p className="min-w-0 flex-1 basis-64">This design was saved somewhere else, for example by an AI app. You still see your own version.</p>
    <button type="button" onClick={() => useStore.getState().loadProject({ id: projectId })} className={bannerButton}>Open the new version</button>
    <button type="button" onClick={() => setDismissed(found)} className={bannerButton}>Not now</button>
  </div>;
}
