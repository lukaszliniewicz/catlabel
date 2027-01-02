import React from 'react';
import { useStore } from '../store';
import Dialog from './Dialog';
import PrinterModelList from './PrinterModelList';

/** Choose a model to design for before the printer is connected. */
export default function OfflinePrinterDialog({ onClose }) {
  const choose = async model => {
    const printer = { ...model, name: `Offline: ${model.name}`, address: `manual-${model.model_id}`, transport: 'offline' };
    const { addManualPrinter, setSelectedPrinter } = useStore.getState();
    addManualPrinter(printer);
    await setSelectedPrinter(printer.address, printer);
    onClose();
  };
  return <Dialog title="Design for a printer that is not here" width="max-w-xl" onClose={onClose}>
    <p className="text-sm leading-relaxed">The model sets the width and resolution of your labels. You can connect the printer later. Printers that look alike can differ, so match the name on the device.</p>
    <PrinterModelList onChoose={choose} />
  </Dialog>;
}
