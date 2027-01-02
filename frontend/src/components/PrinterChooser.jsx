import React, { useEffect, useRef, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { Check, Trash2 } from 'lucide-react';
import { useStore } from '../store';
import { printerLabel } from '../domain/printer';
import OfflinePrinterDialog from './OfflinePrinterDialog';
import PrinterModelDialog from './PrinterModelDialog';
import PrinterScanResult from './PrinterScanResult';
import { hintClass, secondaryButton } from './styles';

const textButton = 'min-h-11 text-sm font-medium underline underline-offset-2';

function PrinterRow({ printer, all, isSelected, onSelect, onRemove }) {
  return <li className="flex items-center border-t border-neutral-200 first:border-t-0 dark:border-neutral-800">
    <button type="button" aria-current={isSelected || undefined} onClick={() => onSelect(printer.address, printer)}
      className={`flex min-h-11 min-w-0 flex-1 items-center gap-3 py-2 text-left text-sm hover:bg-neutral-100 dark:hover:bg-neutral-800 ${isSelected ? 'font-semibold' : ''}`}>
      <Check size={16} className={`shrink-0 ${isSelected ? '' : 'invisible'}`} aria-hidden="true" />
      <span className="min-w-0 flex-1 break-words">{printerLabel(printer, all)}</span>
      <span className="shrink-0 text-xs text-neutral-600 dark:text-neutral-400">{printer.width_mm} mm</span>
    </button>
    {onRemove && <button type="button" onClick={onRemove} aria-label={`Remove ${printer.name}`} title="Remove from the list"
      className="grid size-11 shrink-0 place-items-center text-neutral-600 hover:text-red-700 dark:text-neutral-300 dark:hover:text-red-300"><Trash2 size={16} /></button>}
  </li>;
}

/** Find printers and choose one. Once chosen, only its name and a way to change it remain. */
export default function PrinterChooser() {
  const { address, info, manualPrinters, devices, isScanning, scanPrinters, setSelectedPrinter, removeManualPrinter } = useStore(useShallow(state => ({
    address: state.selectedPrinter, info: state.selectedPrinterInfo, manualPrinters: state.manualPrinters,
    devices: state.printerScan.devices, isScanning: state.printerScan.status === 'scanning', scanPrinters: state.scanPrinters,
    setSelectedPrinter: state.setSelectedPrinter, removeManualPrinter: state.removeManualPrinter
  })));
  const isOffline = info?.transport === 'offline';
  const [isChanging, setIsChanging] = useState(false);
  const [isChoosingModel, setIsChoosingModel] = useState(false);
  const [isDesigningOffline, setIsDesigningOffline] = useState(false);

  const listed = [...devices, ...manualPrinters];
  const printers = info && !listed.some(printer => printer.address === address) ? [info, ...listed] : listed;
  const isListShown = isChanging || !info || isOffline;
  // The button that was pressed may be gone afterwards, so the focus goes to what took its place.
  const area = useRef(null);
  const movesFocus = useRef(false);
  useEffect(() => {
    if (!movesFocus.current) return;
    movesFocus.current = false;
    (area.current.querySelector('[aria-current]') || area.current.querySelector('li button') || area.current.querySelector('button')).focus();
  });

  return <div ref={area} className="space-y-2">
    {info && !isOffline && <div className="text-sm leading-relaxed">
      <p className="font-medium">{printerLabel(info, devices)}</p>
      {info.detection_status && <p className={hintClass}>
        {info.model_name || info.model_id}, prints {info.width_mm} mm wide.
        {info.detection_status === 'recognized' && info.detection_candidates?.length > 0
          && ' Other models use the same name, so choose another one if labels come out wrong.'}
      </p>}
      <div className="flex flex-wrap gap-x-4">
        {!isChanging && <button type="button" onClick={() => { movesFocus.current = true; setIsChanging(true); }} className={textButton}>Change printer</button>}
        {info.detection_status && <button type="button" onClick={() => setIsChoosingModel(true)} className={textButton}>Change model</button>}
      </div>
      {isChoosingModel && <PrinterModelDialog device={info} onClose={() => setIsChoosingModel(false)} />}
    </div>}
    {isListShown && <>
      {printers.length > 0 && <ul aria-label="Printers">
        {printers.map(printer => <PrinterRow key={printer.address} printer={printer} all={devices} isSelected={printer.address === address}
          onSelect={(chosen, details) => { movesFocus.current = true; setSelectedPrinter(chosen, details); setIsChanging(false); }}
          onRemove={printer.transport === 'offline' && (() => {
            movesFocus.current = true;
            removeManualPrinter(printer.address);
            if (printer.address === address) setSelectedPrinter('', null);
          })} />)}
      </ul>}
      <button type="button" disabled={isScanning} onClick={scanPrinters} className={`${secondaryButton} w-full`}>{isScanning ? 'Looking for printers…' : 'Find printers'}</button>
      <PrinterScanResult />
      <button type="button" onClick={() => setIsDesigningOffline(true)} className={textButton}>Design for a printer that is not here</button>
      {isDesigningOffline && <OfflinePrinterDialog onClose={() => setIsDesigningOffline(false)} />}
    </>}
  </div>;
}
