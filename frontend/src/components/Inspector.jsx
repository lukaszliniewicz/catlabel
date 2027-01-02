import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';
import { itemKind } from '../domain/items';
import { useStore } from '../store';
import CanvasObjectList from './properties/CanvasObjectList';
import ElementSettings from './properties/ElementSettings';
import LabelSettings from './properties/LabelSettings';
import SelectionSettings from './properties/SelectionSettings';
import ResizeHandle from './ResizeHandle';
import usePanelWidth from './usePanelWidth';

/** The settings of what is selected, or of the label if nothing is. */
export default function Inspector() {
  const { layout, isOpen, toggleInspector, selectItem, selectedCount, isPreCut, splitMode, setSplitMode } = useStore(useShallow(state => ({
    layout: state.layout, isOpen: state.isInspectorOpen, toggleInspector: state.toggleInspector, selectItem: state.selectItem,
    selectedCount: state.selectedIds.length, isPreCut: state.selectedPrinterInfo?.media_type === 'pre-cut',
    splitMode: state.splitMode, setSplitMode: state.setSplitMode
  })));
  const item = useStore(state => state.items.find(candidate => candidate.id === state.selectedId));
  const session = useStore(state => state.documentSessionId);
  const panel = usePanelWidth(340);

  useEffect(() => { if (isPreCut && splitMode) setSplitMode(false); }, [isPreCut, splitMode, setSplitMode]);

  const isSmall = layout === 'small';
  if (isSmall && !isOpen) return null;
  const title = selectedCount > 1 ? `${selectedCount} objects` : item ? itemKind(item) : 'Label';
  return <section aria-label="Settings of the selection" style={isSmall ? undefined : { width: layout === 'wide' ? panel.width : 300 }}
    className={`relative flex shrink-0 flex-col border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950 ${isSmall ? 'h-1/2 border-t' : 'border-l'}`}>
    <header className="flex min-h-13 shrink-0 items-center gap-2 border-b border-neutral-200 py-1 pl-5 pr-2 dark:border-neutral-800">
      <h2 className="flex-1 text-base font-semibold">{title}</h2>
      {item && <button type="button" onClick={() => selectItem(null)} className="min-h-11 px-3 text-sm font-medium underline underline-offset-2">Label settings</button>}
      {isSmall && <button type="button" onClick={toggleInspector} aria-label="Close" className="grid size-11 place-items-center text-neutral-600 dark:text-neutral-300"><X size={20} /></button>}
    </header>
    <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 pb-5 pt-4">
      <CanvasObjectList />
      {selectedCount > 1 ? <SelectionSettings count={selectedCount} />
        : item ? <ElementSettings key={`${session}-${item.id}`} item={item} />
          : <LabelSettings />}
    </div>
    {layout === 'wide' && <ResizeHandle label="Resize the right panel" side="right" panel={panel} />}
  </section>;
}
