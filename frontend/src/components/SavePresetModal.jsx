import React, { useState } from 'react';
import { useStore } from '../store';
import Dialog, { Field } from './Dialog';
import { hintClass, inputClass, primaryButton, secondaryButton } from './styles';

export default function SavePresetModal({ onClose }) {
  const savePreset = useStore(state => state.savePreset);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [mediaType, setMediaType] = useState(useStore.getState().selectedPrinterInfo?.media_type || 'any');

  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState('');

  const handleSave = async () => {
    setIsSaving(true);
    const isSaved = await savePreset({ name: name.trim(), description: description.trim(), media_type: mediaType });
    setIsSaving(false);
    if (isSaved) { onClose(); return; }
    const { apiError, clearApiError } = useStore.getState();
    setError(apiError || 'The preset could not be saved.');
    clearApiError();
  };

  return <Dialog title="Save label size as preset" isBusy={isSaving} onClose={onClose} onSubmit={handleSave} footer={<>
    <button type="button" disabled={isSaving} onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" disabled={isSaving || !name.trim()} className={primaryButton}>{isSaving ? 'Saving…' : 'Save preset'}</button>
  </>}>
    {error && <p role="alert" className="text-sm text-red-800 dark:text-red-300">{error}</p>}
    <Field label="Name">
      <input maxLength={200} value={name} onChange={event => setName(event.target.value)} placeholder="Spice jar, 40 × 20" className={inputClass} />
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
