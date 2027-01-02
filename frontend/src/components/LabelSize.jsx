import React, { useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';
import { presetTitle } from '../domain/presets';
import { useStore } from '../store';
import PresetPickerModal from './PresetPickerModal';
import SavePresetModal from './SavePresetModal';
import { inputClass, secondaryButton } from './styles';

/** The size of the labels, chosen from the list or saved to it. */
export default function LabelSize() {
  const [dialog, setDialog] = useState(null);
  const { width, height, getPxToMm } = useStore(useShallow(state => ({
    width: state.canvasWidth, height: state.canvasHeight, getPxToMm: state.getPxToMm, dpi: state.currentDpi
  })));
  const preset = useStore(state => state.getActivePreset());
  const mm = px => Number(Number(getPxToMm(px)).toFixed(1));
  const close = () => setDialog(null);
  return <div className="space-y-2">
    <button type="button" onClick={() => setDialog('choose')} className={`${inputClass} flex items-center justify-between gap-2 text-left`}>
      <span className="min-w-0 truncate">{mm(width)} × {mm(height)} mm{preset && `, ${presetTitle(preset)}`}</span>
      <ChevronDown size={16} className="shrink-0" aria-hidden="true" />
    </button>
    {!preset && <button type="button" onClick={() => setDialog('save')} className={`${secondaryButton} w-full`}>Save this size</button>}
    {dialog === 'choose' && <PresetPickerModal onClose={close} />}
    {dialog === 'save' && <SavePresetModal onClose={close} />}
  </div>;
}
