import React, { useId, useState } from 'react';
import { AlertTriangle, ChevronDown } from 'lucide-react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import Dialog, { Field } from './Dialog';
import { inputClass, labelClass, primaryButton, secondaryButton } from './styles';
import IconPicker from './IconPicker';
import PresetPickerModal from './PresetPickerModal';

function initialTemplateData(template, batchMode) {
  const initialData = {};
  (template.fields || []).forEach((field) => {
    let defaultVal = field.default || '';
    if (field.type === 'select' && field.options?.length > 0) {
      defaultVal = field.default || (field.options[0].value || field.options[0]);
    }
    if (field.type === 'boolean') {
      initialData[field.name] = defaultVal === true || defaultVal === 'true';
    } else {
      initialData[field.name] = batchMode && (field.type === 'text' || field.type === 'textarea')
        ? `{{ ${field.name} }}`
        : defaultVal;
    }
  });
  return initialData;
}

export default function TemplateWizardModal({ template, onClose }) {
  return <TemplateWizard key={template.id} template={template} onClose={onClose} />;
}

function TemplateWizard({ template, onClose }) {
  const id = useId();
  const {
    canvasWidth, canvasHeight, setTemplateConfig, clearCanvas
  } = useStore(useShallow((state) => ({
    canvasWidth: state.canvasWidth, canvasHeight: state.canvasHeight,
    setTemplateConfig: state.setTemplateConfig, clearCanvas: state.clearCanvas
  })));
  const [formData, setFormData] = useState(() => initialTemplateData(template, false));
  const [batchMode, setBatchMode] = useState(false);
  const [pickerField, setPickerField] = useState(null);
  const [showPresetPicker, setShowPresetPicker] = useState(false);
  const activePreset = useStore((state) => state.getActivePreset());

  const isSmallLabel = canvasWidth < 250 || canvasHeight < 250;
  const needsSpace = ['shipping_address', 'price_tag'].includes(template.id);
  const showSizeWarning = isSmallLabel && needsSpace;

  const handleGenerate = () => {
    clearCanvas();
    setTemplateConfig(template.id, formData);
    onClose();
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
        : <input type={batchMode && field.type === 'date' ? 'text' : (field.type || 'text')} required={field.required} value={value} onChange={change} className={inputClass} />}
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
          <span className="truncate">{activePreset ? `${activePreset.name} (${activePreset.width_mm} × ${activePreset.height_mm} mm)` : 'Custom size'}</span>
          <ChevronDown size={16} className="shrink-0" />
        </button>
        {showSizeWarning && <p className="mt-2 flex gap-2 text-sm text-amber-800 dark:text-amber-300">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" /> This template is made for larger labels and may look cramped at this size.
        </p>}
      </div>
      {(template.fields || []).map(renderField)}
      <div className="border-t border-neutral-200 pt-3 dark:border-neutral-800">
        <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
          <input type="checkbox" checked={batchMode} className="size-4 accent-blue-700" onChange={event => {
            setBatchMode(event.target.checked);
            setFormData(initialTemplateData(template, event.target.checked));
          }} />
          Fill these fields from batch data
        </label>
      </div>
    </Dialog>
    {pickerField && <IconPicker onClose={() => setPickerField(null)} onSelect={icon => { setField(pickerField, icon); setPickerField(null); }} />}
    {showPresetPicker && <PresetPickerModal onClose={() => setShowPresetPicker(false)} />}
  </>;
}
