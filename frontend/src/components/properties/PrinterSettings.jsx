import React, { useId, useState } from 'react';
import { useStore } from '../../store';
import { useShallow } from 'zustand/react/shallow';
import { inputClass, labelClass } from '../styles';
import { NumberField } from '../NumericInput';
import PrinterModelDialog from '../PrinterModelDialog';
import { darknessName, shownDarkness } from '../../domain/printer';

export default function PrinterSettings() {
  const { selectedPrinter, selectedPrinterInfo, printerProfile, savedPrinterProfile, printerProfileSave, updatePrinterProfile, savePrinterProfile, dither, setDither, canvasWidth, canvasHeight, setCanvasGeometry, getMmToPx, getPxToMm, isRotated } = useStore(useShallow(state => ({
    selectedPrinter: state.selectedPrinter,
    selectedPrinterInfo: state.selectedPrinterInfo,
    printerProfile: state.printerProfile,
    savedPrinterProfile: state.savedPrinterProfile,
    printerProfileSave: state.printerProfileSave,
    updatePrinterProfile: state.updatePrinterProfile,
    savePrinterProfile: state.savePrinterProfile,
    dither: state.dither,
    setDither: state.setDither,
    canvasWidth: state.canvasWidth,
    canvasHeight: state.canvasHeight,
    setCanvasGeometry: state.setCanvasGeometry,
    getMmToPx: state.getMmToPx,
    getPxToMm: state.getPxToMm,
    isRotated: state.isRotated,
  })));
  const tabId = useId();
  const [isChoosingModel, setIsChoosingModel] = useState(false);
  const pInfo = selectedPrinterInfo || {};
  const caps = pInfo.capabilities || {};
  const supportedPaperModes = Array.isArray(pInfo.supported_paper_modes) ? pInfo.supported_paper_modes : [];
  const papers = pInfo.papers || [];
  const maxSpeed = caps.speed?.max || 100;
  const minEnergy = caps.energy?.min || 1000;
  const maxEnergy = caps.energy?.max || 65535;
  const minDensity = caps.density?.min ?? 1;
  const maxDensity = caps.density?.max ?? 5;
  const allowsAutomaticDensity = Boolean(caps.density?.allow_auto);
  const usesRawDensity = caps.density?.scale === 'raw';
  const recommendedMinDensity = caps.density?.recommended_min;
  const recommendedMaxDensity = caps.density?.recommended_max;
  const hardwareDefaults = [
    caps.speed?.available && `Speed ${caps.speed.default ?? 'Auto'}`,
    caps.density?.available && `${usesRawDensity ? 'Density' : 'Darkness'} ${caps.density.default ?? 'Auto'}`,
    caps.energy?.available && `Energy ${caps.energy.default ?? 'Auto'}`,
  ].filter(Boolean).join(', ');

  const isLoaded = Boolean(selectedPrinter && savedPrinterProfile);
  const handleProfileChange = (e) => {
    const { name, value } = e.target;
    if (name === 'paper_mode') {
      updatePrinterProfile({ paper_mode: value || null });
      return;
    }

    const rawValue = Number(value);

    let nextValue = Number.isFinite(rawValue) ? Math.round(rawValue) : 0;

    if (name === 'speed') {
      nextValue = Math.max(0, Math.min(nextValue, maxSpeed));
    } else if (name === 'energy') {
      nextValue = caps.density?.available
        ? Math.max(allowsAutomaticDensity ? 0 : minDensity, Math.min(nextValue, maxDensity))
        : Math.max(0, Math.min(nextValue, maxEnergy));
    } else if (name === 'feed_lines') {
      nextValue = Math.max(0, nextValue);
    }

    updatePrinterProfile({ [name]: nextValue });
  };

  return <>
    <div className="space-y-4 mt-4 pt-4 border-t border-neutral-100 dark:border-neutral-800">
      <h2 className="text-lg font-serif tracking-tight text-neutral-900 dark:text-white pb-2 border-b border-neutral-100 dark:border-neutral-800">Printer settings</h2>

      {selectedPrinter && pInfo.detection_status && <div className="text-xs leading-relaxed text-neutral-700 dark:text-neutral-300">
        <p>Model: <span className="font-semibold">{pInfo.model_name || pInfo.model_id}</span>{' '}
          <button type="button" onClick={() => setIsChoosingModel(true)} className="min-h-11 px-1 font-medium underline underline-offset-2">Change model</button></p>
        {pInfo.detection_status === 'recognized' && pInfo.detection_candidates?.length > 0
          && <p>Other printers also call themselves “{pInfo.name}”. If labels come out wrong, change the model.</p>}
        {isChoosingModel && <PrinterModelDialog device={pInfo} onClose={() => setIsChoosingModel(false)} />}
      </div>}

      <div className="text-xs text-blue-600 dark:text-blue-400 mb-2">
        {selectedPrinter
          ? hardwareDefaults ? `Hardware defaults: ${hardwareDefaults}` : 'This printer uses its own hardware defaults.'
          : 'Select a printer to configure device-specific overrides.'}
      </div>

      <div>
        <label className="flex items-center gap-2 text-xs font-medium text-neutral-600 dark:text-neutral-400 cursor-pointer border px-3 py-2 border-neutral-200 dark:border-neutral-800 rounded-sm hover:bg-neutral-50 dark:hover:bg-neutral-900 w-full mb-4">
          <input type="checkbox" checked={dither} onChange={(e) => setDither(e.target.checked)} />
          Dithering (best for photos)
        </label>
      </div>

      {pInfo.media_type === 'continuous' && pInfo.protocol_family?.includes('p12') && (
        <div className="mb-4 p-3 bg-neutral-50 dark:bg-neutral-900 border border-neutral-200 dark:border-neutral-800 rounded-sm">
          <label className={labelClass}>Adjust tape length</label>
          <div className="flex items-center gap-2 mt-2">
            <button
              onClick={() => setCanvasGeometry(Math.max(getMmToPx(5), canvasWidth - getMmToPx(5)), canvasHeight, isRotated)}
              className="w-8 h-8 flex items-center justify-center bg-white dark:bg-neutral-950 border border-neutral-300 dark:border-neutral-700 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors rounded-sm text-lg font-bold dark:text-white"
            >
              -
            </button>
            <span className="flex-1 text-center text-xs font-bold dark:text-neutral-300">
              {parseFloat(getPxToMm(canvasWidth)).toFixed(0)} mm
            </span>
            <button
              onClick={() => setCanvasGeometry(canvasWidth + getMmToPx(5), canvasHeight, isRotated)}
              className="w-8 h-8 flex items-center justify-center bg-white dark:bg-neutral-950 border border-neutral-300 dark:border-neutral-700 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors rounded-sm text-lg font-bold dark:text-white"
            >
              +
            </button>
          </div>
        </div>
      )}

      {caps.density?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-density`}>
            {usesRawDensity ? 'Print density override' : 'Print darkness'} ({minDensity} - {maxDensity})
          </label>
          {usesRawDensity ? (
            <NumberField id={`${tabId}-density`}
              name="energy"
              min={allowsAutomaticDensity ? 0 : minDensity}
              max={maxDensity}
              step={1}
              value={shownDarkness(printerProfile?.energy, caps.density)}
              onCommit={next => handleProfileChange({ target: { name: 'energy', value: next } })}
              disabled={!isLoaded}
              className={inputClass}
            />
          ) : (
            <select id={`${tabId}-density`}
              name="energy"
              value={shownDarkness(printerProfile?.energy, caps.density)}
              onChange={handleProfileChange}
              disabled={!isLoaded}
              className={inputClass}
            >
              {allowsAutomaticDensity && <option value={0}>Auto</option>}
              {Array.from({ length: Math.max(0, maxDensity - minDensity + 1) }, (_, i) => minDensity + i).map((level) => (
                <option key={level} value={level}>
                  {level} - {darknessName(level, caps.density)}
                </option>
              ))}
            </select>
          )}
          {usesRawDensity && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300 mt-1">
              {allowsAutomaticDensity ? `0 = Auto${caps.density.default != null ? ` (${caps.density.default})` : ''}. ` : ''}
              Protocol range: {minDensity} - {maxDensity}.
              {recommendedMinDensity != null && recommendedMaxDensity != null
                ? ` Model-tuned range: ${recommendedMinDensity} - ${recommendedMaxDensity}.`
                : ' This model has no published tuned range.'}
              {' '}Thermal protection may reduce the effective density while the print head is hot.
            </p>
          )}
        </div>
      )}

      {caps.speed?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-speed`}>Speed override (0 = auto)</label>
          <NumberField id={`${tabId}-speed`}
            name="speed"
            min={0}
            max={maxSpeed}
            value={printerProfile?.speed || 0}
            onCommit={next => handleProfileChange({ target: { name: 'speed', value: next } })}
            disabled={!isLoaded}
            className={inputClass}
          />
          <p className="text-xs text-neutral-600 dark:text-neutral-300 mt-1">
            {pInfo.model ? `Hardware default: ${caps.speed.default || 0}. Max: ${maxSpeed}.` : 'Select a printer to view limits.'}
          </p>
        </div>
      )}

      {selectedPrinter && pInfo.protocol_family === 'v5g' && !caps.speed?.available && <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-300">
        This printer does not expose a speed control. Density adjusts darkness; it is not a speed setting. Bluetooth transfer and printer firmware determine throughput.
      </p>}

      {caps.energy?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-energy`}>Energy override (0 = auto)</label>
          <NumberField id={`${tabId}-energy`}
            name="energy"
            min={0}
            max={maxEnergy}
            step={caps.energy.step || 500}
            value={printerProfile?.energy || 0}
            onCommit={next => handleProfileChange({ target: { name: 'energy', value: next } })}
            disabled={!isLoaded}
            className={inputClass}
          />
          <p className="text-xs text-neutral-600 dark:text-neutral-300 mt-1">
            {pInfo.model ? `Safe range: ${minEnergy} - ${maxEnergy}. Default: ${caps.energy.default || 5000}.` : 'Select a printer to view limits.'}
          </p>
        </div>
      )}

      {caps.feed?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-feed`}>Feed lines (tear padding)</label>
          <NumberField id={`${tabId}-feed`}
            name="feed_lines"
            min={0}
            max={caps.feed.max}
            value={printerProfile?.feed_lines ?? (caps.feed.default ?? 50)}
            onCommit={next => handleProfileChange({ target: { name: 'feed_lines', value: next } })}
            disabled={!isLoaded}
            className={inputClass}
          />
        </div>
      )}

      {papers.length > 0 && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-paper`}>Paper</label>
          <select id={`${tabId}-paper`}
            name="paper_preset"
            value={printerProfile?.paper_preset || ''}
            onChange={e => updatePrinterProfile({
              paper_preset: e.target.value,
              paper_mode: papers.find(({ key }) => key === e.target.value).paper_mode,
            })}
            disabled={!isLoaded}
            className={inputClass}
          >
            {supportedPaperModes.map(mode => (
              <optgroup key={mode.value} label={mode.label}>
                {papers.filter(paper => paper.paper_mode === mode.value).map(paper => (
                  <option key={paper.key} value={paper.key}>{paper.label}</option>
                ))}
              </optgroup>
            ))}
          </select>
          <p className="text-xs text-neutral-600 dark:text-neutral-300 mt-1">
            Choose the paper in the printer. A wider label is scaled down to fit it.
          </p>
        </div>
      )}

      {papers.length === 0 && supportedPaperModes.length > 0 && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-paper-mode`}>Paper mode</label>
          <select id={`${tabId}-paper-mode`}
            name="paper_mode"
            value={printerProfile?.paper_mode || supportedPaperModes[0]?.value || ''}
            onChange={handleProfileChange}
            disabled={!isLoaded}
            className={inputClass}
          >
            {supportedPaperModes.map((mode) => (
              <option key={mode.value} value={mode.value}>
                {mode.label || mode.value}
              </option>
            ))}
          </select>
          <p className="text-xs text-neutral-600 dark:text-neutral-300 mt-1">
            Controls media alignment for printers whose firmware supports labels, marks, folders, or tattoo paper.
          </p>
        </div>
      )}

      {isLoaded && <p role="status" aria-live="polite" className="text-xs text-neutral-600 dark:text-neutral-300">
        {{ idle: 'Changes are saved for this printer as you make them.', saving: 'Saving printer settings…', saved: 'Printer settings saved.', failed: '' }[printerProfileSave.status]}
      </p>}
      {printerProfileSave.status === 'failed' && <div role="alert" className="text-sm text-red-800 dark:text-red-300">
        {printerProfileSave.error}
        <button type="button" onClick={savePrinterProfile} className="ml-2 min-h-11 px-2 underline">Try again</button>
      </div>}
    </div>

  </>;
}
