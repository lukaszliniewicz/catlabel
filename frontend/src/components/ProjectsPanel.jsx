import React from 'react';
import { FilePlus2 } from 'lucide-react';
import { useStore } from '../store';
import ProjectTree from './ProjectTree';
import { secondaryButton } from './styles';

/** Saved designs, and a way to begin another one. */
export default function ProjectsPanel() {
  const startNew = () => {
    useStore.getState().startNewDesign();
    useStore.getState().finishLeftPanel('projects');
  };
  return <div className="space-y-3">
    <button type="button" onClick={startNew} title="Undo brings the open design back" className={`${secondaryButton} flex w-full items-center justify-center gap-2`}>
      <FilePlus2 size={16} aria-hidden="true" /> New design
    </button>
    <ProjectTree />
  </div>;
}
