import React from 'react';
import { useStore } from '../store';
import DocumentHeader from './DocumentHeader';
import PrintControls from './PrintControls';
import SettingsMenu from './SettingsMenu';
import { UndoControls, ZoomControls } from './ViewControls';

const barClass = 'z-30 shrink-0 border-b border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950';

/** What should never need looking for: the design and its state, undo, zoom, the printer and Print. */
export default function TopBar({ onOpenHarness }) {
  const isSmall = useStore(state => state.layout === 'small');
  const settings = <SettingsMenu onOpenHarness={onOpenHarness} />;
  if (isSmall) return <header className={`${barClass} px-2 py-1`}>
    <h1 className="sr-only">CatLabel</h1>
    <div className="flex items-center gap-1 pl-2"><DocumentHeader /><UndoControls />{settings}</div>
    <div className="flex items-center justify-between gap-1 py-1"><ZoomControls /><PrintControls /></div>
  </header>;
  return <header className={`${barClass} flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-1.5`}>
    <h1 className="sr-only">CatLabel</h1>
    <div className="flex min-w-0 flex-1 basis-80 items-center gap-3">
      <img src="/logo.webp" alt="" draggable={false} className="size-8 shrink-0 object-contain max-xl:hidden" />
      <DocumentHeader />
    </div>
    <UndoControls />
    <ZoomControls />
    <div className="flex min-w-0 flex-1 basis-72 items-center justify-end gap-3">{settings}<PrintControls /></div>
  </header>;
}
