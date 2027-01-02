import React, { useState } from 'react';
import { useStore } from '../store';
import { printerLabel } from '../domain/printer';
import PrinterModelDialog from './PrinterModelDialog';

const actionClass = 'min-h-11 text-left font-medium underline underline-offset-2';

/** Say what a scan found, and offer the devices that CatLabel cannot name by itself. */
export default function PrinterScanResult({ onChosen }) {
  const { status, devices, unrecognized, failures } = useStore(state => state.printerScan);
  // False while closed. Null asks first which device is the printer.
  const [asked, setAsked] = useState(false);
  const shared = unrecognized.filter(device => device.detection_candidates);
  const isDone = status === 'done';
  const found = devices.length + shared.length;

  return <div className="text-xs leading-relaxed text-neutral-700 dark:text-neutral-300">
    <div role="status" className="space-y-2">
      {failures.length > 0 && <div className="border-l-2 border-amber-500 pl-3 text-neutral-800 dark:text-neutral-200">
        <p>{isDone ? 'Part of the scan failed:' : 'The scan failed:'}</p>
        {failures.map(failure => <p key={failure}>{failure}</p>)}
      </div>}
      {isDone && <p>{found > 0
        ? `Found ${found === 1 ? 'one printer' : `${found} printers`}.`
        : 'No printers found. Switch the printer on, close its phone app, then scan again.'}</p>}
    </div>
    {isDone && shared.map(device => <div key={device.address}>
      <button type="button" className={actionClass} onClick={() => setAsked(device)}>{printerLabel(device, [...devices, ...unrecognized])}: choose its model</button>
    </div>)}
    {isDone && unrecognized.length > shared.length && <button type="button" className={actionClass} onClick={() => setAsked(null)}>
      Is your printer not listed?
    </button>}
    {asked !== false && <PrinterModelDialog device={asked} onChosen={onChosen} onClose={() => setAsked(false)} />}
  </div>;
}
