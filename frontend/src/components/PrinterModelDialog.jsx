import React, { useState } from 'react';
import { useStore } from '../store';
import { modelKey, modelsOfName } from '../domain/printer';
import { errorMessage } from '../state/errors';
import Dialog from './Dialog';
import PrinterModelList from './PrinterModelList';

const WRONG_MODEL = 'A wrong model prints nonsense or nothing. You can change it at any time.';

const explain = ({ name, detection_status, detection_candidates, model_name }) => {
  if (detection_status === 'ambiguous') return `Several printers call themselves “${name}”. Choose the one whose app came with yours. ${WRONG_MODEL}`;
  if (detection_status === 'unknown') return `CatLabel does not know the name “${name}”. Choose the model that is printed on the device or in its manual. ${WRONG_MODEL}`;
  return `CatLabel treats “${name}” as ${model_name}.${detection_candidates?.length ? ' Other printers use the same name.' : ''} If labels come out wrong, choose another model.`;
};

/** Ask which model a device is. Without a device, ask first which device is the printer. */
export default function PrinterModelDialog({ device: given = null, onChosen, onClose }) {
  const unrecognized = useStore(state => state.printerScan.unrecognized);
  const choosePrinterModel = useStore(state => state.choosePrinterModel);
  const [device, setDevice] = useState(given);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState(null);

  const choose = async model => {
    setIsSaving(true);
    setError(null);
    try {
      await choosePrinterModel(device, model);
      onClose();
      onChosen?.();
    } catch (failure) {
      setError(errorMessage(failure, 'This choice could not be saved.'));
      setIsSaving(false);
    }
  };

  if (!device) {
    return <Dialog title="Which of these is your printer?" onClose={onClose}>
      <p className="text-sm leading-relaxed">CatLabel does not know the names of these Bluetooth devices. If yours is not here, switch it on, close its phone app and scan again.</p>
      <ul>
        {unrecognized.map(item => <li key={item.address}>
          <button type="button" onClick={() => setDevice(item)} className="flex min-h-11 w-full items-center justify-between gap-3 border-t border-neutral-200 px-2 py-2 text-left text-sm hover:bg-blue-50 dark:border-neutral-800 dark:hover:bg-blue-900/20">
            <span className="truncate font-semibold">{item.name}</span>
            <span className="shrink-0 text-xs text-neutral-600 dark:text-neutral-400">{item.display_address}</span>
          </button>
        </li>)}
      </ul>
    </Dialog>;
  }
  const sameName = device.detection_candidates?.length ? modelsOfName(device) : [];
  return <Dialog title="Which printer is this?" width="max-w-xl" isBusy={isSaving} onClose={onClose}>
    <p className="text-sm leading-relaxed">{explain(device)}</p>
    {error && <p role="alert" className="border-l-2 border-red-500 pl-3 text-sm">{error}</p>}
    <PrinterModelList suggested={sameName} currentKey={device.model_id && modelKey(device)} disabled={isSaving} onChoose={choose} />
  </Dialog>;
}
