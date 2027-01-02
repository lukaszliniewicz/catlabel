import React from 'react';
import { useStore } from '../store';
import ConfirmActionDialog from './ConfirmActionDialog';

export default function ProjectSwitchDialog() {
  const name = useStore(state => state.pendingProjectLoad?.summary.name);
  const cancel = useStore(state => state.cancelProjectLoad);
  const confirm = useStore(state => state.confirmProjectLoad);
  return <ConfirmActionDialog title="Open another project?" actionLabel="Discard edits and open" cancelLabel="Keep editing"
    message={`Opening ${name || 'this project'} will replace your unsaved edits. Keep editing and save first if you want to retain them.`}
    onClose={cancel} onConfirm={confirm} />;
}
