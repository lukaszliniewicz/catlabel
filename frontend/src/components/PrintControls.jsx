import React, { useEffect, useRef, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { Printer, X } from 'lucide-react';
import { useStore } from '../store';
import { countLabels, describePrint, pagesToPrint } from '../domain/printRequest';
import { shortcutLetter } from '../utils/canvasShortcuts';
import PrintStatus from './PrintStatus';
import { primaryButton } from './styles';

const RECEIPT_MS = 12_000;

/** Print what the button says. The panel has the same button next to the settings. */
export function PrintButton({ disabled = false, className = '' }) {
  const { count, isBusy, requestPrint } = useStore(useShallow(state => ({
    count: countLabels(state, pagesToPrint(state)), isBusy: state.isPreparingForPrint || state.isPrinting, requestPrint: state.requestPrint
  })));
  // A button that is switched off while it has the focus would lose it.
  return <button type="button" disabled={disabled} aria-disabled={isBusy} onClick={() => { if (!isBusy) requestPrint(pagesToPrint(useStore.getState())); }}
    className={`${primaryButton} whitespace-nowrap tabular-nums aria-disabled:cursor-default aria-disabled:opacity-50 ${className}`}>
    {isBusy ? 'Printing…' : count === 1 ? 'Print label' : `Print ${count.toLocaleString()} labels`}
  </button>;
}

/** The printer and the Print button in the top bar. While the panel is closed, news about a print appears below them. */
export default function PrintControls() {
  const { isOpen, setOpen, printer, isSmall, isBusy, receipt, problem, clearPrintResult } = useStore(useShallow(state => ({
    isOpen: state.isPrintPanelOpen, setOpen: state.setPrintPanelOpen, printer: state.selectedPrinterInfo, isSmall: state.layout === 'small',
    isBusy: state.isPreparingForPrint || state.isPrinting, receipt: state.lastPrintReceipt, problem: state.printProblem,
    clearPrintResult: state.clearPrintResult
  })));
  const message = useStore(describePrint);
  const [seenReceipt, setSeenReceipt] = useState(null);
  const printerButton = useRef(null);
  useEffect(() => {
    if (!receipt) return undefined;
    const timer = setTimeout(() => setSeenReceipt(receipt), RECEIPT_MS);
    return () => clearTimeout(timer);
  }, [receipt]);
  useEffect(() => {
    const keyDown = event => {
      if (shortcutLetter(event) !== 'p' || event.shiftKey) return;
      event.preventDefault(); // The browser would print the editor.
      if (!document.querySelector('[aria-modal="true"]')) useStore.getState().setPrintPanelOpen(true);
    };
    window.addEventListener('keydown', keyDown);
    return () => window.removeEventListener('keydown', keyDown);
  }, []);

  const hasNews = isBusy || problem || (receipt && receipt !== seenReceipt);
  return <div className="relative flex min-w-0 items-stretch">
    <span role="status" className="sr-only">{message}</span>
    <button ref={printerButton} type="button" aria-expanded={isOpen} onClick={() => setOpen(!isOpen)} title="Printer and print settings (Ctrl+P)"
      className="flex min-h-11 min-w-0 max-w-48 items-center gap-2 border border-r-0 border-neutral-500 px-3 text-sm hover:bg-neutral-100 dark:hover:bg-neutral-800">
      <Printer size={18} className="shrink-0" aria-hidden="true" />
      <span className="truncate">{printer?.name || (isSmall ? 'Printer' : 'Choose a printer')}</span>
    </button>
    <PrintButton />
    {!isOpen && hasNews && <div className="absolute right-0 top-full z-30 mt-2 flex w-80 max-w-[calc(100vw-1rem)] items-start gap-2 border border-neutral-300 bg-white p-4 shadow-xl dark:border-neutral-700 dark:bg-neutral-900">
      <div className="min-w-0 flex-1"><PrintStatus /></div>
      {!isBusy && <button type="button" aria-label="Dismiss" onClick={() => { clearPrintResult(); printerButton.current?.focus(); }}
        className="-mr-2 -mt-2 grid size-9 shrink-0 place-items-center text-neutral-600 hover:text-neutral-900 dark:text-neutral-300 dark:hover:text-white"><X size={16} /></button>}
    </div>}
  </div>;
}
