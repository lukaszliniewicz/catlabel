import React, { useId, useState } from 'react';
import { useStore } from '../../store';
import { useShallow } from 'zustand/react/shallow';
import { inputClass, labelClass } from '../styles';
import { NumberField } from '../NumericInput';
import LazyFeature from '../LazyFeature';
import { darknessName, shownDarkness } from '../../domain/printer';

const PrintPreviewModal = React.lazy(() => import('../PrintPreviewModal'));

export default function PrinterSettings() {
  const { selectedPrinter, selectedPrinterInfo, printerProfile, savedPrinterProfile, printerProfileSave, updatePrinterProfile, savePrinterProfile, dither, setDither } = useStore(useShallow(state => ({
    selectedPrinter: state.selectedPrinter,
    selectedPrinterInfo: state.selectedPrinterInfo,
    printerProfile: state.printerProfile,
    savedPrinterProfile: state.savedPrinterProfile,
    printerProfileSave: state.printerProfileSave,
    updatePrinterProfile: state.updatePrinterProfile,
    savePrinterProfile: state.savePrinterProfile,
    dither: state.dither,
    setDither: state.setDither,
  })));
  const tabId = useId();
  const [isPreviewing, setIsPreviewing] = useState(false);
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

  return <div className="space-y-4">
      {caps.density?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-density`}>
            {usesRawDensity ? 'Print density' : 'Print darkness'}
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
                  {level}, {darknessName(level, caps.density).toLowerCase()}
                </option>
              ))}
            </select>
          )}
          {usesRawDensity && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300 mt-1">
              From {minDensity} to {maxDensity}{allowsAutomaticDensity && ', or 0 to leave it to the printer'}{caps.density.default != null && `, usually ${caps.density.default}`}.
              {recommendedMinDensity != null && recommendedMaxDensity != null && ` ${recommendedMinDensity} to ${recommendedMaxDensity} suits this model.`}
              {' '}A hot print head may print lighter than this.
            </p>
          )}
        </div>
      )}

      {caps.speed?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-speed`}>Speed</label>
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
            Up to {maxSpeed}, or 0 for the usual speed{caps.speed.default ? ` (${caps.speed.default})` : ''}.
          </p>
        </div>
      )}

      {selectedPrinter && pInfo.protocol_family === 'v5g' && !caps.speed?.available && <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-300">
        This printer chooses its own speed.
      </p>}

      {caps.energy?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-energy`}>Heat</label>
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
            From {minEnergy.toLocaleString()} to {maxEnergy.toLocaleString()}. More heat prints darker. 0 uses the normal setting ({(caps.energy.default || 5000).toLocaleString()}).
          </p>
        </div>
      )}

      {caps.feed?.available && (
        <div>
          <label className={labelClass} htmlFor={`${tabId}-feed`}>Blank lines after printing, for tearing off</label>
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
            Tells the printer how to find the start of the next label.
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

      <div>
        <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
          <input type="checkbox" checked={dither} onChange={event => setDither(event.target.checked)} className="size-4 accent-blue-700" />
          Dithering (best for photos)
        </label>
        <button type="button" onClick={() => setIsPreviewing(true)} className="min-h-11 text-sm font-medium underline underline-offset-2">Preview in black and white</button>
        {isPreviewing && <LazyFeature label="preview" onClose={() => setIsPreviewing(false)}><PrintPreviewModal onClose={() => setIsPreviewing(false)} /></LazyFeature>}
      </div>
    </div>;
}
