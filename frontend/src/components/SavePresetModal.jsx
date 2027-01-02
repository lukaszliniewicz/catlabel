import React, { useState } from 'react';
import { useStore } from '../store';
import Dialog, { Field } from './Dialog';
import { hintClass, inputClass, primaryButton, secondaryButton } from './styles';

export default function SavePresetModal({ onClose }) {
  const savePreset = useStore(state => state.savePreset);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [mediaType, setMediaType] = useState(useStore.getState().selectedPrinterInfo?.media_type || 'any');

  const handleSave = () => {
    if (!name.trim()) return;
    savePreset({ name: name.trim(), description: description.trim(), media_type: mediaType });
    onClose();
  };

  return <Dialog title="Save label size as preset" onClose={onClose} onSubmit={handleSave} footer={<>
    <button type="button" onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" disabled={!name.trim()} className={primaryButton}>Save preset</button>
  </>}>
    <Field label="Name">
      <input value={name} onChange={event => setName(event.target.value)} placeholder="Spice jar, 40 × 20" className={inputClass} />
    </Field>
    <div>
      <Field label="Paper">
        <select value={mediaType} onChange={event => setMediaType(event.target.value)} className={inputClass}>
          <option value="continuous">Continuous roll (most cat printers)</option>
          <option value="pre-cut">Pre-cut labels (Niimbot D and B series)</option>
          <option value="any">Any</option>
        </select>
      </Field>
      <p className={hintClass}>Keeps a layout for pre-cut labels from being printed sideways on a continuous roll.</p>
    </div>
    <Field label="Note for the assistant (optional)">
      <textarea value={description} onChange={event => setDescription(event.target.value)} rows={3}
        placeholder="When to use this size" className={inputClass} />
    </Field>
  </Dialog>;
}
