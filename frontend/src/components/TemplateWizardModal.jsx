import React, { lazy, useId, useState } from 'react';
import { AlertTriangle, ChevronDown } from 'lucide-react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import Dialog, { Field } from './Dialog';
import { hintClass, inputClass, labelClass, primaryButton, secondaryButton } from './styles';
import { presetTitle } from '../domain/presets';
import { hasOwnContent } from '../state/slices/document';
import LazyFeature from './LazyFeature';
import PresetPickerModal from './PresetPickerModal';

const IconPicker = lazy(() => import('./IconPicker'));

const isText = ({ type }) => type === 'text' || type === 'textarea' || type === 'date';

const initialValues = template => Object.fromEntries((template.fields || []).map(({ name, type, default: value, options }) => {
  if (type === 'boolean') return [name, value === true || value === 'true'];
  return [name, value || (type === 'select' && (options?.[0]?.value || options?.[0])) || ''];
}));

export default function TemplateWizardModal({ template, onClose }) {
  const { canvasWidth, canvasHeight, getMmToPx, getPxToMm, createFromTemplate, setLeftPanel, finishLeftPanel } = useStore(useShallow(state => ({
    canvasWidth: state.canvasWidth, canvasHeight: state.canvasHeight, getMmToPx: state.getMmToPx, getPxToMm: state.getPxToMm, createFromTemplate: state.createFromTemplate,
    setLeftPanel: state.setLeftPanel, finishLeftPanel: state.finishLeftPanel
  })));
  const id = useId();
  const [formData, setFormData] = useState(() => initialValues(template));
  const [isSeries, setIsSeries] = useState(false);
  const [pickerField, setPickerField] = useState(null);
  const [showPresetPicker, setShowPresetPicker] = useState(false);
  // A new size is kept here until the label is created, so that Cancel leaves the design alone.
  const [preset, setPreset] = useState(null);
  const activePreset = useStore(state => state.getActivePreset());
  const needsNewLabel = useStore(state => hasOwnContent(state, state.currentPage));

  const shown = preset || activePreset;
  const [width, height] = preset ? [getMmToPx(preset.width_mm), getMmToPx(preset.height_mm)] : [canvasWidth, canvasHeight];
  const mm = px => Number(Number(getPxToMm(px)).toFixed(1));
  const showSizeWarning = Math.min(width, height) < 250 && ['shipping_address', 'price_tag'].includes(template.id);

  const handleGenerate = () => {
    const fields = (template.fields || []).filter(isText).map(({ name }) => name);
    const tags = Object.fromEntries(fields.map(name => [name, `{{ ${name} }}`]));
    createFromTemplate(template.id, isSeries ? { ...formData, ...tags } : formData, {
      preset, row: isSeries ? Object.fromEntries(fields.map(name => [name, formData[name]])) : null
    });
    onClose();
    if (isSeries) setLeftPanel('data');
    else finishLeftPanel('templates');
  };

  const setField = (name, value) => setFormData(previous => ({ ...previous, [name]: value }));
  const renderField = field => {
    const value = formData[field.name] || '';
    const change = event => setField(field.name, event.target.value);
    if (field.type === 'boolean') {
      return <label key={field.name} className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
        <input type="checkbox" checked={Boolean(value)} onChange={event => setField(field.name, event.target.checked)} className="size-4 accent-blue-700" />
        {field.label}
      </label>;
    }
    if (field.type === 'icon') {
      return <div key={field.name} role="group" aria-label={field.label}>
        <p className={labelClass}>{field.label}</p>
        <div className="flex items-center gap-3">
          {value ? <img src={value} alt="Chosen icon" className="size-11 border border-neutral-300 bg-white object-contain p-1 dark:border-neutral-700" />
            : <span className="text-sm text-neutral-600 dark:text-neutral-400">None</span>}
          <button type="button" onClick={() => setPickerField(field.name)} className={secondaryButton}>Choose icon</button>
        </div>
      </div>;
    }
    return <Field key={field.name} label={field.label}>
      {field.type === 'textarea' ? <textarea value={value} onChange={change} className={inputClass} rows={4} />
        : field.type === 'select' ? <select value={value} onChange={change} className={inputClass}>
          {field.options?.map(option => <option key={option.value || option} value={option.value || option}>{option.label || option}</option>)}
        </select>
        : <input type={field.type || 'text'} required={field.required} value={value} onChange={change} className={inputClass} />}
    </Field>;
  };

  return <>
    <Dialog title={template.name} onClose={onClose} onSubmit={handleGenerate} footer={<>
      <button type="button" onClick={onClose} className={secondaryButton}>Cancel</button>
      <button type="submit" className={primaryButton}>Create label</button>
    </>}>
      <p className="text-sm">{template.description}</p>
      <div>
        <p id={`${id}-size`} className={labelClass}>Label size</p>
        <button type="button" aria-describedby={`${id}-size`} onClick={() => setShowPresetPicker(true)} className={`${inputClass} flex items-center justify-between gap-2 text-left`}>
          <span className="truncate">{shown ? `${shown.width_mm} × ${shown.height_mm} mm, ${presetTitle(shown)}` : `${mm(width)} × ${mm(height)} mm`}</span>
          <ChevronDown size={16} className="shrink-0" />
        </button>
        {showSizeWarning && <p className="mt-2 flex gap-2 text-sm text-amber-800 dark:text-amber-300">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" /> This template is made for larger labels and may look cramped at this size.
        </p>}
      </div>
      {(template.fields || []).map(renderField)}
      <div className="border-t border-neutral-200 pt-3 dark:border-neutral-800">
        <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
          <input type="checkbox" checked={isSeries} className="size-4 accent-blue-700" onChange={event => setIsSeries(event.target.checked)} />
          Print a series with different texts
        </label>
        {isSeries && <p className={hintClass}>Each text field becomes a column under Data, and the values above become the first row.</p>}
        {needsNewLabel && <p className={hintClass}>The label in view has elements of its own, so this goes on a new label.</p>}
      </div>
    </Dialog>
    {pickerField && <LazyFeature label="icon picker" onClose={() => setPickerField(null)}><IconPicker onClose={() => setPickerField(null)} onSelect={icon => { setField(pickerField, icon); setPickerField(null); }} /></LazyFeature>}
    {showPresetPicker && <PresetPickerModal onClose={() => setShowPresetPicker(false)} activeId={shown?.id} onSelect={setPreset} />}
  </>;
}
