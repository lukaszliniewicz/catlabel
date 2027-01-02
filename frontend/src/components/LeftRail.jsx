import React, { lazy, useEffect } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { FolderOpen, LayoutTemplate, Loader2, Plus, SlidersHorizontal, Sparkles, Table2, X } from 'lucide-react';
import { useStore } from '../store';
import AddPanel, { ImportStatus } from './AddPanel';
import BatchDataPanel from './BatchDataPanel';
import LazyFeature from './LazyFeature';
import ProjectsPanel from './ProjectsPanel';
import ResizeHandle from './ResizeHandle';
import { useAiRequest } from './useAiRequestOwner';
import useMediaImport from './useMediaImport';
import usePanelWidth from './usePanelWidth';

const TemplatesPanel = lazy(() => import('./TemplatesPanel'));
const AIAssistant = lazy(() => import('./AIAssistant'));

const PANELS = {
  add: ['Add', Plus], templates: ['Templates', LayoutTemplate], data: ['Data', Table2],
  projects: ['Projects', FolderOpen], assistant: ['Assistant', Sparkles]
};
const PLACE = {
  wide: 'relative shrink-0 border-r',
  medium: 'absolute inset-y-0 left-20 z-20 w-80 border-r shadow-xl',
  small: 'shrink-0 border-t'
};
const MESSAGE_MS = 8_000;

function RailButton({ icon: Icon, label, isOpen, isBusy = false, ...button }) {
  return <button type="button" aria-expanded={isOpen} aria-label={isBusy ? `${label}, working` : undefined} {...button}
    className={`flex min-h-16 w-full flex-col items-center justify-center gap-1.5 text-xs focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-600 ${isOpen
      ? 'bg-blue-50 font-semibold text-blue-800 dark:bg-blue-950 dark:text-blue-200'
      : 'text-neutral-700 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-800'}`}>
    {isBusy ? <Loader2 size={20} className="animate-spin" aria-hidden="true" /> : <Icon size={20} aria-hidden="true" />}
    {label}
  </button>;
}

/** What can be put on a label and where designs are kept, one panel at a time beside the canvas. */
export default function LeftRail() {
  const { open, setOpen, layout, isInspectorOpen, toggleInspector } = useStore(useShallow(state => ({
    open: state.leftPanel, setOpen: state.setLeftPanel, layout: state.layout,
    isInspectorOpen: state.isInspectorOpen, toggleInspector: state.toggleInspector
  })));
  const isSmall = layout === 'small';
  const isDocked = layout === 'wide';
  const isAssistantBusy = useAiRequest(state => state.busyKind === 'live');
  const panel = usePanelWidth(320);
  // An import goes on while another panel is open.
  const mediaImport = useMediaImport();
  const { busy, message, clear } = mediaImport;
  useEffect(() => {
    if (busy || !message) return undefined;
    const timer = setTimeout(clear, MESSAGE_MS);
    return () => clearTimeout(timer);
  }, [busy, message, clear]);

  const close = () => {
    document.getElementById(`rail-${open}`)?.focus();
    setOpen(null);
  };
  // React also passes on what happens in the dialogs that open from here.
  const closeOnEscape = event => { if (!isDocked && event.key === 'Escape' && event.currentTarget.contains(event.target)) close(); };

  return <>
    <nav aria-label="Tools" className={`z-20 flex shrink-0 border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950 ${isSmall ? 'border-t' : 'w-20 flex-col border-r'}`}>
      {Object.entries(PANELS).map(([name, [label, icon]]) =>
        <RailButton key={name} id={`rail-${name}`} icon={icon} label={label} isOpen={open === name} isBusy={name === 'assistant' && isAssistantBusy}
          onClick={() => setOpen(open === name ? null : name)} />)}
      {isSmall && <RailButton icon={SlidersHorizontal} label="Edit" isOpen={isInspectorOpen} onClick={toggleInspector} />}
    </nav>
    {open && <section aria-label={PANELS[open][0]} onKeyDown={closeOnEscape} style={isDocked ? { width: panel.width } : undefined}
      className={`flex flex-col border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950 ${PLACE[layout]} ${isSmall && open !== 'add' ? 'h-1/2' : ''}`}>
      <header className="flex shrink-0 items-center justify-between border-b border-neutral-200 py-1 pl-5 pr-2 dark:border-neutral-800">
        <h2 className="text-base font-semibold">{PANELS[open][0]}</h2>
        <button type="button" onClick={close} aria-label={`Close ${PANELS[open][0].toLowerCase()}`}
          className="grid size-11 place-items-center text-neutral-600 hover:text-neutral-900 dark:text-neutral-300 dark:hover:text-white"><X size={20} /></button>
      </header>
      <div className={`flex min-h-0 flex-1 flex-col overflow-y-auto ${isSmall ? 'p-3' : 'p-5'}`}>
        {open === 'add' && <AddPanel mediaImport={mediaImport} isRow={isSmall} />}
        {open === 'templates' && <LazyFeature label="templates" inline onClose={close}><TemplatesPanel /></LazyFeature>}
        {open === 'data' && <BatchDataPanel />}
        {open === 'projects' && <ProjectsPanel />}
        {open === 'assistant' && <LazyFeature label="assistant" inline onClose={close}><AIAssistant /></LazyFeature>}
      </div>
      {isDocked && <ResizeHandle label="Resize the left panel" side="left" panel={panel} />}
    </section>}
    {open !== 'add' && (message || mediaImport.error) && <div className={`absolute z-10 flex max-w-xs items-start gap-2 border border-neutral-300 bg-white p-4 shadow-xl dark:border-neutral-700 dark:bg-neutral-900 ${isSmall ? 'bottom-18 left-4' : 'bottom-4 left-24'}`}>
      <ImportStatus {...mediaImport} />
      {!busy && <button type="button" aria-label="Dismiss" onClick={clear} className="-mr-2 -mt-2 grid size-9 shrink-0 place-items-center text-neutral-600 dark:text-neutral-300"><X size={16} /></button>}
    </div>}
  </>;
}
