import React, { useState } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import Dialog, { Field } from './Dialog';
import { inputClass, primaryButton, secondaryButton } from './styles';

export default function DateToolModal({ onClose }) {
  const { addItem, canvasWidth, settings } = useStore(useShallow((state) => ({
    addItem: state.addItem, canvasWidth: state.canvasWidth, settings: state.settings
  })));
  const [mode, setMode] = useState('today');
  const [offsetDays, setOffsetDays] = useState(1);
  const [customDate, setCustomDate] = useState('');
  const [format, setFormat] = useState('YYYY-MM-DD');

  const generateDateString = () => {
    let targetDate = new Date();
    if (mode === 'offset') {
      targetDate.setDate(targetDate.getDate() + parseInt(offsetDays, 10));
    } else if (mode === 'custom' && customDate) {
      const [year, month, day] = customDate.split('-').map(Number);
      targetDate = new Date(year, month - 1, day);
    }

    const yyyy = targetDate.getFullYear();
    const mm = String(targetDate.getMonth() + 1).padStart(2, '0');
    const dd = String(targetDate.getDate()).padStart(2, '0');

    if (format === 'YYYY-MM-DD') return `${yyyy}-${mm}-${dd}`;
    if (format === 'DD/MM/YYYY') return `${dd}/${mm}/${yyyy}`;
    if (format === 'MM/DD/YYYY') return `${mm}/${dd}/${yyyy}`;
    return targetDate.toDateString();
  };

  const handleAdd = () => {
    const dateText = generateDateString();
    const defaultFont = settings.default_font || 'RobotoCondensed.ttf';
    
    addItem({
      id: Date.now().toString(),
      type: 'text',
      text: dateText,
      x: 0,
      y: 50,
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
    <button type="submit" data-dialog-initial-focus className={primaryButton}>Add to label</button>
  </>}>
    <div role="group" aria-label="Which date" className="flex gap-2">
      {[['today', 'Today'], ['offset', 'Days ahead'], ['custom', 'Choose']].map(([value, label]) =>
        <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)} className={modeClass(mode === value)}>{label}</button>)}
    </div>
    {mode === 'offset' && <Field label="Days from today">
      <input type="number" value={offsetDays} onChange={event => setOffsetDays(event.target.value)} className={inputClass} />
    </Field>}
    {mode === 'custom' && <Field label="Date">
      <input type="date" value={customDate} onChange={event => setCustomDate(event.target.value)} className={`${inputClass} scheme-light dark:scheme-dark`} />
    </Field>}
    <Field label="Format">
      <select value={format} onChange={event => setFormat(event.target.value)} className={inputClass}>
        {['YYYY-MM-DD', 'DD/MM/YYYY', 'MM/DD/YYYY'].map(value => <option key={value}>{value}</option>)}
      </select>
    </Field>
    <p className="text-sm">On the label: <strong>{generateDateString()}</strong></p>
  </Dialog>;
}
