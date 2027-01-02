import React, { useState } from 'react';
import { Star, Trash2 } from 'lucide-react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import ConfirmActionDialog from './ConfirmActionDialog';
import Dialog from './Dialog';
import { suitsPrinter } from '../domain/labelFit';
import { headingClass } from './styles';

function PresetCard({ p, recommended, activePresetId, printerMediaType, onSelect, onDelete }) {
  const disabled = ((printerMediaType === 'pre-cut' && p.media_type === 'continuous') || (printerMediaType === 'continuous' && p.media_type === 'pre-cut'));
  const isActive = activePresetId === p.id;

  const scale = Math.min(140 / p.width_mm, 50 / p.height_mm);

  return <div className="relative">
    <button
      type="button"
      onClick={() => onSelect(p)}
      disabled={disabled}
      className={`flex h-full w-full flex-col items-center p-3 rounded-lg border text-left transition-all relative overflow-hidden ${
        isActive
          ? 'border-blue-500 bg-blue-50 dark:bg-blue-900/20 shadow-xs ring-1 ring-blue-500'
          : disabled
            ? 'opacity-40 cursor-not-allowed border-neutral-200 dark:border-neutral-800'
            : 'border-neutral-200 dark:border-neutral-800 hover:border-blue-300 dark:hover:border-blue-700 hover:bg-neutral-50 dark:hover:bg-neutral-800/50 cursor-pointer'
      }`}
      title={disabled ? 'Incompatible with current printer media type' : p.description || p.name}
    >
      {recommended && (
        <div className="absolute top-0 right-0 bg-amber-400 text-white p-1 rounded-bl-lg shadow-xs">
          <Star size={10} fill="currentColor" />
        </div>
      )}
      <div className="h-16 w-full flex items-center justify-center mb-3 bg-neutral-100 dark:bg-neutral-900 rounded-sm border border-neutral-200 dark:border-neutral-800 overflow-hidden">
        <div
          style={{ width: p.width_mm * scale, height: p.height_mm * scale }}
          className="bg-white border border-neutral-300 shadow-xs relative flex items-center justify-center overflow-hidden"
        >
          {p.split_mode && (
            <div className="absolute inset-0 flex flex-col justify-evenly">
              <div className="border-b border-red-400 border-dashed w-full h-0"></div>
            </div>
          )}
          {p.border === 'box' && <div className="absolute inset-0 border border-black"></div>}
          {p.border === 'top' && <div className="absolute top-0 left-0 right-0 border-t border-black"></div>}
          {p.border === 'bottom' && <div className="absolute bottom-0 left-0 right-0 border-b border-black"></div>}
          {p.border === 'cut_line' && <div className="absolute bottom-0 left-0 right-0 border-b border-black border-dashed"></div>}
        </div>
      </div>
      <div className="w-full text-center">
        <div className="text-xs font-bold dark:text-white truncate w-full" title={p.name}>{p.name}</div>
        <div className="text-xs text-neutral-500 mt-1">{p.width_mm} × {p.height_mm} mm</div>
      </div>
    </button>
    {p.built_in === false && <button type="button" aria-label={`Delete ${p.name}`} title="Delete this preset" onClick={() => onDelete(p)}
      className="absolute left-0 top-0 grid size-11 place-items-center text-neutral-600 hover:text-red-700 dark:text-neutral-300 dark:hover:text-red-300"><Trash2 size={14} /></button>}
  </div>;
}

function PresetSection({ title, presets, ...card }) {
  if (presets.length === 0) return null;
  return (
    <div className="mb-6">
      <h3 className={`${headingClass} mb-3`}>{title}</h3>
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
        {presets.map((p) => <PresetCard key={p.id} p={p} {...card} />)}
      </div>
    </div>
  );
}

/** Choose a label size. `onSelect` takes the choice instead of resizing the design at once. */
export default function PresetPickerModal({ onClose, onSelect, activeId }) {
  const { labelPresets, applyPreset, selectedPrinterInfo, paperKey } = useStore(useShallow((state) => ({
    labelPresets: state.labelPresets, applyPreset: state.applyPreset, selectedPrinterInfo: state.selectedPrinterInfo,
    paperKey: state.printerProfile?.paper_preset
  })));
  const activePreset = useStore((state) => state.getActivePreset());
  const [deletion, setDeletion] = useState(null);

  const isOwnBrand = (p) => p.name.toLowerCase().includes((selectedPrinterInfo?.vendor || '').toLowerCase());
  const recommendedPresets = labelPresets
    .filter((p) => selectedPrinterInfo?.width_px && suitsPrinter(p, selectedPrinterInfo, paperKey))
    .sort((a, b) => isOwnBrand(b) - isOwnBrand(a));
  const continuousPresets = labelPresets.filter((p) => p.media_type === 'continuous' && !recommendedPresets.includes(p));
  const precutPresets = labelPresets.filter((p) => p.media_type === 'pre-cut' && !recommendedPresets.includes(p));
  const universalPresets = labelPresets.filter((p) => p.media_type !== 'continuous' && p.media_type !== 'pre-cut' && !recommendedPresets.includes(p));

  const handleSelect = (preset) => {
    (onSelect || applyPreset)(preset);
    onClose();
  };

  const confirmDelete = async () => {
    setDeletion({ ...deletion, busy: true, error: '' });
    const { deletePreset, clearApiError } = useStore.getState();
    if (await deletePreset(deletion.preset.id)) { setDeletion(null); return; }
    setDeletion({ ...deletion, busy: false, error: useStore.getState().apiError || 'The preset could not be deleted.' });
    clearApiError();
  };
  const card = { activePresetId: activeId ?? activePreset?.id, printerMediaType: selectedPrinterInfo?.media_type, onSelect: handleSelect,
    onDelete: preset => setDeletion({ preset, busy: false, error: '' }) };

  return <Dialog title="Choose a label size" width="max-w-3xl" onClose={onClose}>
    <PresetSection {...card} title="Suits your printer" presets={recommendedPresets} recommended />
    <PresetSection {...card} title="Continuous roll" presets={continuousPresets} />
    <PresetSection {...card} title="Pre-cut labels" presets={precutPresets} />
    <PresetSection {...card} title="Any paper" presets={universalPresets} />
    {deletion && <ConfirmActionDialog title={`Delete ${deletion.preset.name}?`} message="This label size leaves the list. Your designs stay as they are."
      actionLabel="Delete preset" busy={deletion.busy} error={deletion.error} onConfirm={confirmDelete} onClose={() => setDeletion(null)} />}
  </Dialog>;
}
