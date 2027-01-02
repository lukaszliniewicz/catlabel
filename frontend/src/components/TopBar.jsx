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
  // One structure for every width, so that a dialog opened from here survives a change of it. In a small window
  // zoom and printing go to a second row.
  return <header className={`${barClass} flex flex-wrap items-center gap-y-1 ${isSmall ? 'justify-between gap-x-1 px-2 py-1' : 'gap-x-4 px-4 py-1.5'}`}>
    <h1 className="sr-only">CatLabel</h1>
    <div className={`flex min-w-0 flex-1 items-center gap-3 ${isSmall ? 'basis-0 pl-2' : 'basis-80'}`}>
      <img src="/logo.webp" alt="" draggable={false} className="size-8 shrink-0 object-contain max-xl:hidden" />
      <DocumentHeader />
    </div>
    <UndoControls />
    <div className={isSmall ? 'order-2' : ''}><ZoomControls /></div>
    <div className={isSmall ? 'contents' : 'flex min-w-0 flex-1 basis-72 items-center justify-end gap-3'}>
      <SettingsMenu onOpenHarness={onOpenHarness} />
      <div className={isSmall ? 'order-2 min-w-0' : 'min-w-0'}><PrintControls /></div>
    </div>
    {isSmall && <div className="order-1 basis-full" />}
  </header>;
}
