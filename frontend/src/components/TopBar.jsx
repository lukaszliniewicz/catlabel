import React from 'react';
import DocumentHeader from './DocumentHeader';
import PrintControls from './PrintControls';
import SettingsMenu from './SettingsMenu';
import ViewControls from './ViewControls';

/** What should never need looking for: the design and its state, undo, zoom, the printer and Print. */
export default function TopBar({ onOpenHarness }) {
  return <header className="z-30 flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-neutral-200 bg-white px-4 py-1.5 dark:border-neutral-800 dark:bg-neutral-950">
    <h1 className="sr-only">CatLabel</h1>
    <div className="flex min-w-0 flex-1 basis-96 items-center gap-3">
      <img src="/logo.webp" alt="" draggable={false} className="size-8 shrink-0 object-contain max-xl:hidden" />
      <DocumentHeader />
    </div>
    <ViewControls />
    <div className="flex min-w-0 flex-1 basis-72 items-center justify-end gap-3">
      <SettingsMenu onOpenHarness={onOpenHarness} />
      <PrintControls />
    </div>
  </header>;
}
