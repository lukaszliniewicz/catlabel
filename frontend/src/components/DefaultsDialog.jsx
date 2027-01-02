import React, { useState } from 'react';
import { useStore } from '../store';
import Dialog, { Field } from './Dialog';
import FontField from './properties/FontField';
import { hintClass, inputClass, primaryButton, secondaryButton } from './styles';

/** What new elements and the assistant start from. */
export default function DefaultsDialog({ onClose }) {
  const isSaving = useStore(state => state.settingsSaveStatus === 'saving');
  const [draft, setDraft] = useState(() => {
    const { default_font, intended_media_type } = useStore.getState().settings;
    return { default_font, intended_media_type: intended_media_type || 'unknown' };
  });
  const [error, setError] = useState('');
  const save = async () => {
    const { settings, updateSettingsAPI } = useStore.getState();
    if (await updateSettingsAPI({ ...settings, ...draft })) onClose();
    else setError(useStore.getState().settingsSaveError || 'The defaults could not be saved.');
  };
  return <Dialog title="Defaults" isBusy={isSaving} onClose={onClose} onSubmit={save} footer={<>
    <button type="button" disabled={isSaving} onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" disabled={isSaving} className={primaryButton}>{isSaving ? 'Saving…' : 'Save'}</button>
  </>}>
    <div>
      <FontField label="Font" name="default_font" value={draft.default_font} onChange={font => setDraft(current => ({ ...current, default_font: font }))} />
      <p className={hintClass}>For new text, for HTML, and for text without a font of its own.</p>
    </div>
    <div>
      <Field label="Paper">
        <select name="intended_media_type" value={draft.intended_media_type} onChange={event => setDraft({ ...draft, intended_media_type: event.target.value })} className={inputClass}>
          <option value="unknown">Not set, the assistant asks</option>
          <option value="continuous">Continuous roll</option>
          <option value="pre-cut">Pre-cut labels</option>
          <option value="both">Both</option>
        </select>
      </Field>
      <p className={hintClass}>Tells the assistant what to design for while no printer is chosen.</p>
    </div>
    {error && <p role="alert" className="border-l-2 border-red-500 pl-3 text-sm">{error}</p>}
  </Dialog>;
}
