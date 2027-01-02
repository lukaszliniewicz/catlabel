import React from 'react';
import { useShallow } from 'zustand/react/shallow';
import { Redo2, Undo2, ZoomIn, ZoomOut } from 'lucide-react';
import { useStore } from '../store';
import { currentZoom, nextZoom } from '../domain/zoom';

function IconButton({ icon: Icon, label, hint, ...button }) {
  return <button type="button" aria-label={label} title={hint ? `${label} (${hint})` : label} {...button}
    className="grid size-11 place-items-center rounded text-neutral-700 hover:bg-neutral-100 disabled:opacity-40 disabled:hover:bg-transparent dark:text-neutral-300 dark:hover:bg-neutral-800">
    <Icon size={18} aria-hidden="true" />
  </button>;
}

export function UndoControls() {
  const { undo, redo, canUndo, canRedo } = useStore(useShallow(state => ({
    undo: state.undo, redo: state.redo, canUndo: state.canUndo, canRedo: state.canRedo
  })));
  return <div className="flex items-center">
    <IconButton icon={Undo2} label="Undo" hint="Ctrl+Z" disabled={!canUndo} onClick={undo} />
    <IconButton icon={Redo2} label="Redo" hint="Ctrl+Y" disabled={!canRedo} onClick={redo} />
  </div>;
}

export function ZoomControls() {
  const { zoom, isFitted, setZoomScale } = useStore(useShallow(state => ({
    zoom: currentZoom(state), isFitted: state.zoomScale === null, setZoomScale: state.setZoomScale
  })));
  const percent = Math.round(zoom * 100);
  return <div className="flex items-center">
    <IconButton icon={ZoomOut} label="Zoom out" onClick={() => setZoomScale(nextZoom(zoom, -1))} />
    <button type="button" aria-pressed={isFitted} aria-label={`Show the whole label, now at ${percent}%`} title="Show the whole label" onClick={() => setZoomScale(null)}
      className="min-h-11 min-w-14 rounded text-center text-sm tabular-nums hover:bg-neutral-100 dark:hover:bg-neutral-800">{percent}%</button>
    <IconButton icon={ZoomIn} label="Zoom in" onClick={() => setZoomScale(nextZoom(zoom, 1))} />
  </div>;
}
