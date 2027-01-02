import React, { useEffect, useRef, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { X } from 'lucide-react';
import { useStore } from '../store';
import { pagesToPrint, printObstacle } from '../domain/printRequest';
import { getPageIndices } from '../utils/canvasPages';
import { MAX_PRINT_COPIES } from '../utils/batchData';
import LabelFitNotice from './LabelFitNotice';
import { NumberField } from './NumericInput';
import PresetPickerModal from './PresetPickerModal';
import { PrintButton } from './PrintControls';
import PrinterChooser from './PrinterChooser';
import PrinterSettings from './properties/PrinterSettings';
import PrintStatus from './PrintStatus';
import { headingClass, hintClass, inputClass } from './styles';

function Section({ title, children }) {
  return <section className="space-y-3 border-b border-neutral-200 px-5 py-4 last:border-b-0 dark:border-neutral-800">
    <h3 className={headingClass}>{title}</h3>
    {children}
  </section>;
}

function LabelsToPrint() {
  const { pages, chosen, rows, copies, setPrintCopies } = useStore(useShallow(state => ({
    pages: getPageIndices(state).length, chosen: pagesToPrint(state).length, rows: state.batchRecords?.length || 1,
    copies: state.printCopies, setPrintCopies: state.setPrintCopies
  })));
  const hasTicks = useStore(state => getPageIndices(state).some(page => state.selectedPagesForPrint.includes(page)));
  return <>
    {pages > 1 && (hasTicks
      ? <div className="flex items-center justify-between gap-3 text-sm">
        <p>{chosen} of {pages} labels, as ticked on the canvas.</p>
        <button type="button" onClick={() => useStore.setState({ selectedPagesForPrint: [] })} className="min-h-11 shrink-0 font-medium underline underline-offset-2">Print all</button>
      </div>
      : <p className="text-sm">All {pages} labels. To print only some, tick them on the canvas.</p>)}
    {rows > 1 && <p className="text-sm">Each label is printed once for each of the {rows.toLocaleString()} rows of data.</p>}
    <label className="flex items-center justify-between gap-3 text-sm">
      {pages > 1 || rows > 1 ? 'Copies of each' : 'Copies'}
      <NumberField min={1} max={MAX_PRINT_COPIES} value={copies} onCommit={next => setPrintCopies(Math.round(next))} className={`${inputClass} !w-24`} />
    </label>
  </>;
}

function OpenPrintPanel({ onClose }) {
  const ref = useRef(null);
  const obstacle = useStore(printObstacle);
  const isSelected = useStore(state => Boolean(state.selectedPrinter));
  const [isChoosingSize, setIsChoosingSize] = useState(false);
  useEffect(() => {
    const opener = document.activeElement;
    const panel = ref.current;
    panel.focus();
    return () => { if (panel.contains(document.activeElement) || document.activeElement === document.body) opener?.focus?.(); };
  }, []);
  // React also passes on what happens in the dialogs that open from here.
  const closeOnEscape = event => { if (event.key === 'Escape' && event.currentTarget.contains(event.target)) onClose(); };

  return <section ref={ref} tabIndex={-1} aria-label="Print" onKeyDown={closeOnEscape}
    className="absolute inset-y-0 right-0 z-20 flex w-90 max-w-full flex-col border-l border-neutral-200 bg-white shadow-xl focus:outline-none dark:border-neutral-800 dark:bg-neutral-950">
    <header className="flex shrink-0 items-center justify-between border-b border-neutral-200 py-1 pl-5 pr-2 dark:border-neutral-800">
      <h2 className="text-base font-semibold">Print</h2>
      <button type="button" onClick={onClose} aria-label="Close" className="grid size-11 place-items-center text-neutral-600 hover:text-neutral-900 dark:text-neutral-300 dark:hover:text-white"><X size={20} /></button>
    </header>
    <div className="min-h-0 flex-1 overflow-y-auto">
      <Section title="Printer">
        <PrinterChooser />
        <LabelFitNotice onChooseSize={() => setIsChoosingSize(true)} />
      </Section>
      <Section title="Labels"><LabelsToPrint /></Section>
      <Section title="Settings">
        {!isSelected && <p className={hintClass}>Choose a printer to see its darkness, speed and paper.</p>}
        <PrinterSettings />
      </Section>
    </div>
    <footer className="shrink-0 space-y-3 border-t border-neutral-200 p-5 dark:border-neutral-800">
      <PrintStatus />
      {obstacle && <p className="text-sm">{obstacle}</p>}
      <PrintButton disabled={Boolean(obstacle)} className="w-full" />
    </footer>
    {isChoosingSize && <PresetPickerModal onClose={() => setIsChoosingSize(false)} />}
  </section>;
}

/** Everything that decides what comes out of the printer, beside the label. */
export default function PrintPanel() {
  const { isOpen, setOpen } = useStore(useShallow(state => ({ isOpen: state.isPrintPanelOpen, setOpen: state.setPrintPanelOpen })));
  return isOpen ? <OpenPrintPanel onClose={() => setOpen(false)} /> : null;
}
