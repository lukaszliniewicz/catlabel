import React, { useId, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';
import { printWidthPx } from '../../domain/labelFit';
import { presetTitle } from '../../domain/presets';
import { useStore } from '../../store';
import { MAX_PRINT_COPIES } from '../../utils/batchData';
import { Field } from '../Dialog';
import LabelFitNotice from '../LabelFitNotice';
import { MmScrubberInput, NumberField, ScrubberInput } from '../NumericInput';
import PresetPickerModal from '../PresetPickerModal';
import SavePresetModal from '../SavePresetModal';
import SettingsSection from '../SettingsSection';
import { hintClass, inputClass, secondaryButton } from '../styles';
import { BackgroundHtml, TemplateFields } from './TemplateSettings';

const DIRECTIONS = [[false, 'Across the roll'], [true, 'Along the roll']];
const PAPER_SIZES = [['A6', 105, 148], ['A5', 148, 210]];

function Size() {
  const id = useId();
  const [dialog, setDialog] = useState(null);
  const { width, height, isRotated, setCanvasGeometry, setIsRotated, printer, paperKey, getPxToMm } = useStore(useShallow(state => ({
    width: state.canvasWidth, height: state.canvasHeight, isRotated: state.isRotated, setCanvasGeometry: state.setCanvasGeometry, setIsRotated: state.setIsRotated,
    printer: state.selectedPrinterInfo, paperKey: state.printerProfile?.paper_preset, getPxToMm: state.getPxToMm, dpi: state.currentDpi
  })));
  const preset = useStore(state => state.getActivePreset());
  const mm = px => Number(Number(getPxToMm(px)).toFixed(1));
  const close = () => setDialog(null);
  return <SettingsSection title="Size">
    <button type="button" onClick={() => setDialog('choose')} className={`${inputClass} flex items-center justify-between gap-2 text-left`}>
      <span className="min-w-0 truncate">{mm(width)} × {mm(height)} mm{preset && `, ${presetTitle(preset)}`}</span>
      <ChevronDown size={16} className="shrink-0" aria-hidden="true" />
    </button>
    <div className="flex gap-3">
      <MmScrubberInput name="width" label="Width" value={width} onChange={event => setCanvasGeometry(Number(event.target.value), height)} />
      <MmScrubberInput name="height" label="Height" value={height} onChange={event => setCanvasGeometry(width, Number(event.target.value))} />
    </div>
    <fieldset>
      <legend className="mb-1.5 text-xs font-medium leading-6 text-neutral-600 dark:text-neutral-300">Text runs</legend>
      <div className="flex border border-neutral-300 dark:border-neutral-700">
        {DIRECTIONS.map(([value, label]) => <label key={label} className={`flex min-h-11 flex-1 cursor-pointer items-center justify-center px-2 text-sm has-focus-visible:outline-2 has-focus-visible:outline-blue-600 ${isRotated === value
          ? 'bg-blue-50 font-semibold text-blue-800 dark:bg-blue-950 dark:text-blue-200' : 'hover:bg-neutral-100 dark:hover:bg-neutral-800'}`}>
          <input type="radio" name={id} checked={isRotated === value} onChange={() => setIsRotated(value)} className="sr-only" />{label}
        </label>)}
      </div>
      {printer?.width_px && <p className={hintClass}>{printer.name} prints {mm(printWidthPx(printer, paperKey))} mm across the roll.</p>}
    </fieldset>
    <LabelFitNotice onChooseSize={() => setDialog('choose')} />
    {!preset && <button type="button" onClick={() => setDialog('save')} className={`${secondaryButton} w-full`}>Save this size</button>}
    {dialog === 'choose' && <PresetPickerModal onClose={close} />}
    {dialog === 'save' && <SavePresetModal onClose={close} />}
  </SettingsSection>;
}

function Border() {
  const { border, setBorder, thickness, setThickness } = useStore(useShallow(state => ({
    border: state.canvasBorder, setBorder: state.setCanvasBorder, thickness: state.canvasBorderThickness, setThickness: state.setCanvasBorderThickness
  })));
  return <SettingsSection title="Border">
    <div className="flex gap-3">
      <Field label="Lines" className="flex-1">
        <select value={border} onChange={event => setBorder(event.target.value)} className={inputClass}>
          <option value="none">None</option>
          <option value="box">All around</option>
          <option value="top">Top</option>
          <option value="bottom">Bottom</option>
          <option value="cut_line">Dashed, to cut along</option>
        </select>
      </Field>
      {border !== 'none' && <ScrubberInput name="canvasBorderThickness" label="Thickness" value={thickness || 4} onChange={event => setThickness(Number(event.target.value))} />}
    </div>
  </SettingsSection>;
}

function Strips() {
  const { isOn, setSplitMode, isPreCut, setCanvasGeometry, getMmToPx } = useStore(useShallow(state => ({
    isOn: state.splitMode, setSplitMode: state.setSplitMode, isPreCut: state.selectedPrinterInfo?.media_type === 'pre-cut',
    setCanvasGeometry: state.setCanvasGeometry, getMmToPx: state.getMmToPx
  })));
  return <div>
    <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm has-disabled:cursor-default has-disabled:opacity-60">
      {/* A design made for a roll may still ask for strips. It must be possible to turn them off. */}
      <input type="checkbox" checked={Boolean(isOn)} disabled={isPreCut && !isOn} onChange={event => setSplitMode(event.target.checked)} className="size-4 accent-blue-700" />
      Print in strips
    </label>
    <p className={hintClass}>{isPreCut ? 'Labels that are already cut cannot be joined.' : 'For designs wider than the printer. Tape the strips together afterwards.'}</p>
    {isOn && <div className="mt-2 flex gap-2">{PAPER_SIZES.map(([name, width, height]) =>
      <button key={name} type="button" onClick={() => setCanvasGeometry(getMmToPx(width), getMmToPx(height), false)} className={`${secondaryButton} flex-1`}>{name}</button>)}</div>}
  </div>;
}

function RepeatLabel() {
  const [copies, setCopies] = useState(1);
  return <div className="flex items-end gap-3">
    <Field label="Copies to edit separately" className="flex-1">
      <NumberField min={1} max={MAX_PRINT_COPIES} value={copies} onCommit={next => setCopies(Math.round(next))} className={inputClass} />
    </Field>
    <button type="button" onClick={() => useStore.getState().multiplyWorkspace(copies)} className={secondaryButton}>Add labels</button>
  </div>;
}

/** What applies to the label as a whole. */
export default function LabelSettings() {
  return <>
    <TemplateFields />
    <Size />
    <Border />
    <SettingsSection title="Advanced" isFolded>
      <Strips />
      <RepeatLabel />
      <BackgroundHtml />
    </SettingsSection>
  </>;
}
