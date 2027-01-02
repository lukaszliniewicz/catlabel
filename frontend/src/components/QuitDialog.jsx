import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useStore } from '../store';
import { apiJson } from '../utils/apiClient';
import { errorMessage } from '../state/errors';
import Dialog from './Dialog';
import { primaryButton, secondaryButton } from './styles';

/** Stop the server behind this page, which goes on after the page is closed. */
export default function QuitDialog({ onClose }) {
  const hasUnsavedChanges = useStore(state => state.isDocumentDirty);
  // A very large design does not fit in the browser's storage, which can also be full or switched off.
  const isLosingChanges = useStore(state => state.isDocumentDirty && state.hasDraftFailed);
  const [isPrinting, setIsPrinting] = useState(false);
  const [progress, setProgress] = useState('asking');
  const [failure, setFailure] = useState('');
  useEffect(() => {
    apiJson('/api/quit').then(({ printing }) => setIsPrinting(printing === true), () => {});
  }, []);
  const quit = async () => {
    setProgress('stopping');
    try {
      await apiJson('/api/quit', { method: 'POST' });
      setProgress('stopped');
    } catch (error) {
      setFailure(errorMessage(error, 'CatLabel could not be stopped.'));
      setProgress('asking');
    }
  };

  // The editor stays underneath, because it still keeps a copy of unsaved work in the browser.
  if (progress === 'stopped') return createPortal(<div role="alert" className="fixed inset-0 z-100 grid place-content-center gap-2 bg-white p-6 text-center text-neutral-900 dark:bg-neutral-950 dark:text-white">
    <p className="text-lg font-semibold">CatLabel is closed.</p>
    <p className="text-sm">You can close this tab. Start CatLabel again when you need it, and your designs will be here.</p>
  </div>, document.body);
  return <Dialog title="Quit CatLabel?" onClose={onClose} isBusy={progress === 'stopping'} footer={<>
    <button type="button" onClick={onClose} disabled={progress === 'stopping'} className={secondaryButton}>Cancel</button>
    <button type="button" onClick={quit} disabled={progress === 'stopping'} className={primaryButton}>{progress === 'stopping' ? 'Quitting' : isLosingChanges ? 'Quit without saving' : 'Quit'}</button>
  </>}>
    {isPrinting && <p className="text-sm font-semibold">A label is being printed. Quitting stops it.</p>}
    <p className="text-sm">The editor, connected AI agents and printing stop working until you start CatLabel again.</p>
    {isLosingChanges && <p className="text-sm font-semibold">This design has changes that are not saved, and this browser cannot keep a copy of them. Cancel and save the design to keep them.</p>}
    {hasUnsavedChanges && !isLosingChanges && <p className="text-sm">This design has changes that are not saved. This browser keeps a copy and offers it next time.</p>}
    {failure && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{failure}</p>}
  </Dialog>;
}
