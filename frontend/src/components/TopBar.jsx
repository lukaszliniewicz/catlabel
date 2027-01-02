import React from 'react';
import { Menu } from 'lucide-react';
import { useStore } from '../store';
import DocumentHeader from './DocumentHeader';
import PrintControls from './PrintControls';
import SettingsMenu from './SettingsMenu';
import ViewControls from './ViewControls';

/** What should never need looking for: the design and its state, undo, zoom, the printer and Print. */
export default function TopBar({ onOpenHarness }) {
  const isNarrow = useStore(state => state.isNarrowLayout);
  return <header className="z-30 flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-b border-neutral-200 bg-white px-4 py-1.5 dark:border-neutral-800 dark:bg-neutral-950">
    <h1 className="sr-only">CatLabel</h1>
    <div className="flex min-w-0 flex-1 basis-96 items-center gap-3">
      {isNarrow && <button type="button" onClick={() => useStore.getState().toggleSidebar()} className="flex min-h-11 items-center gap-2 border border-neutral-500 px-3 text-sm hover:bg-neutral-100 dark:hover:bg-neutral-800">
        <Menu size={18} aria-hidden="true" />Projects</button>}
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
