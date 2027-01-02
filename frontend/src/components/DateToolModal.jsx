import React, { useState } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import Dialog, { Field } from './Dialog';
import { formatDate } from '../domain/variables';
import { inputClass, primaryButton, secondaryButton } from './styles';

const MAX_DAYS = 36500;

export default function DateToolModal({ onClose }) {
  const { insertItem, canvasWidth, settings } = useStore(useShallow((state) => ({
    insertItem: state.insertItem, canvasWidth: state.canvasWidth, settings: state.settings
  })));
  const [mode, setMode] = useState('today');
  const [offsetDays, setOffsetDays] = useState(1);
  const [customDate, setCustomDate] = useState('');
  const [format, setFormat] = useState('YYYY-MM-DD');
  const [isLive, setIsLive] = useState(true);

  const days = mode === 'offset' ? Number(offsetDays) || 0 : 0;
  const date = mode === 'custom' ? new Date(`${customDate}T12:00`) : new Date();
  date.setDate(date.getDate() + days);
  const isValid = !Number.isNaN(date.getTime()) && (mode !== 'offset' || (offsetDays !== '' && Number.isInteger(days) && Math.abs(days) <= MAX_DAYS));
  const shown = isValid ? formatDate(date, format) : '';
  const canBeLive = mode !== 'custom';
  const tag = `{{ $date${days ? (days > 0 ? '+' : '') + days : ''}${format === 'YYYY-MM-DD' ? '' : ` | ${format}`} }}`;

  const handleAdd = () => {
    const defaultFont = settings.default_font || 'RobotoCondensed.ttf';
    
    insertItem({
      type: 'text',
      text: canBeLive && isLive ? tag : shown,
      size: 32,
      weight: 700,
      font: defaultFont,
      width: canvasWidth,
      align: 'center'
    });
    onClose();
  };

  const modeClass = isActive => `min-h-11 flex-1 border px-3 text-sm ${isActive
    ? 'border-blue-700 bg-blue-50 text-blue-800 dark:border-blue-400 dark:bg-blue-950 dark:text-blue-200'
    : 'border-neutral-300 hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800'}`;

  return <Dialog title="Add a date" width="max-w-sm" onClose={onClose} onSubmit={handleAdd} footer={<>
    <button type="button" onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" disabled={!isValid} data-dialog-initial-focus className={primaryButton}>Add to label</button>
  </>}>
    <div role="group" aria-label="Which date" className="flex gap-2">
      {[['today', 'Today'], ['offset', 'Days ahead'], ['custom', 'Choose']].map(([value, label]) =>
        <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)} className={modeClass(mode === value)}>{label}</button>)}
    </div>
    {mode === 'offset' && <Field label="Days from today">
      <input type="number" step={1} min={-MAX_DAYS} max={MAX_DAYS} value={offsetDays} onChange={event => setOffsetDays(event.target.value)} className={inputClass} />
    </Field>}
    {mode === 'custom' && <Field label="Date">
      <input type="date" value={customDate} onChange={event => setCustomDate(event.target.value)} className={`${inputClass} scheme-light dark:scheme-dark`} />
    </Field>}
    <Field label="Format">
      <select value={format} onChange={event => setFormat(event.target.value)} className={inputClass}>
        {['YYYY-MM-DD', 'DD/MM/YYYY', 'MM/DD/YYYY'].map(value => <option key={value}>{value}</option>)}
      </select>
    </Field>
    {canBeLive && <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
      <input type="checkbox" checked={isLive} onChange={event => setIsLive(event.target.checked)} className="size-4 accent-blue-700" />
      Use the date of the day it is printed
    </label>}
    <p className="text-sm">{isValid ? <>On the label{canBeLive && isLive ? ' today' : ''}: <strong>{shown}</strong></>
      : mode === 'offset' ? 'Enter a whole number of days.' : 'Choose a date.'}</p>
  </Dialog>;
}
