import React, { useEffect, useId, useState } from 'react';
import { useStore } from '../store';
import { modelKey, modelOrigin } from '../domain/printer';
import { headingClass, hintClass, inputClass, labelClass, secondaryButton } from './styles';

const BRANDS = [['', 'All'], ['niimbot', 'Niimbot'], ['phomemo', 'Phomemo'], ['generic', 'Other brands']];
const WIDTHS = [[16, 'Up to 15 mm wide'], [30, '24 mm wide'], [60, 'About 50 mm wide'], [90, 'About 75 mm wide'], [Infinity, '100 mm wide and more']];
const MEDIA = { continuous: 'continuous roll', 'pre-cut': 'pre-cut labels' };

const searchText = model => [
  model.name, model.model_id, modelOrigin(model), model.protocol_family, model.protocol_variant, `${model.width_mm} mm`
].join(' ').toLowerCase();

function ModelButton({ model, isCurrent, disabled, onChoose }) {
  return <button type="button" disabled={disabled} aria-current={isCurrent || undefined} onClick={() => onChoose(model)}
    className={`flex min-h-11 w-full items-center justify-between gap-3 border-t border-neutral-200 px-2 py-2 text-left hover:bg-blue-50 disabled:opacity-50 dark:border-neutral-800 dark:hover:bg-blue-900/20 ${isCurrent ? 'bg-blue-50 dark:bg-blue-900/20' : ''}`}>
    <span className="min-w-0">
      <span className="block text-sm font-semibold text-neutral-900 dark:text-white">{model.name}</span>
      <span className="block text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
        {[modelOrigin(model), `${model.width_mm} mm`, MEDIA[model.media_type]].filter(Boolean).join(' · ')}
      </span>
    </span>
    <span className="shrink-0 text-xs text-neutral-600 dark:text-neutral-400">{isCurrent ? 'In use' : `${model.dpi} dpi`}</span>
  </button>;
}

/** Every model that CatLabel prints on, with the likely ones first. */
export default function PrinterModelList({ suggested = [], currentKey, disabled = false, onChoose }) {
  const id = useId();
  const { status, models, error } = useStore(state => state.printerModels);
  const loadPrinterModels = useStore(state => state.loadPrinterModels);
  const [search, setSearch] = useState('');
  const [brand, setBrand] = useState('');
  useEffect(() => { loadPrinterModels(); }, [loadPrinterModels]);

  if (status === 'failed') {
    return <div role="alert" className="border-l-2 border-red-500 pl-3 text-sm">
      <p>{error}</p>
      <button type="button" className={`${secondaryButton} mt-3`} onClick={loadPrinterModels}>Try again</button>
    </div>;
  }
  if (status !== 'ready') return <p role="status" className="text-sm">Loading the printer models…</p>;

  const buttons = list => list.map(model => <ModelButton key={modelKey(model)} model={model} disabled={disabled}
    isCurrent={modelKey(model) === currentKey} onChoose={onChoose} />);
  const likely = suggested.map(key => models.find(model => modelKey(model) === key)).filter(Boolean);
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const found = models
    .filter(model => (!brand || model.vendor === brand) && words.every(word => searchText(model).includes(word)))
    .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  const groups = WIDTHS.map(([limit, title], index) => [
    title, found.filter(({ width_mm }) => width_mm < limit && width_mm >= (WIDTHS[index - 1]?.[0] ?? 0))
  ]).filter(([, list]) => list.length > 0);

  return <div className="space-y-5">
    {likely.length > 0 && <section>
      <h3 className={`${headingClass} mb-2`}>Models with this name</h3>
      {buttons(likely)}
    </section>}
    <section className="space-y-3">
      {likely.length > 0 && <h3 className={headingClass}>All models</h3>}
      <div>
        <label className={labelClass} htmlFor={id}>Search by model, app or width</label>
        <input id={id} type="search" value={search} onChange={event => setSearch(event.target.value)} className={inputClass} />
      </div>
      <div role="group" aria-label="Brand" className="flex flex-wrap gap-2">
        {BRANDS.map(([value, name]) => <button key={value} type="button" aria-pressed={brand === value} onClick={() => setBrand(value)}
          className={`min-h-9 border px-3 text-xs ${brand === value
            ? 'border-blue-600 bg-blue-50 font-semibold text-blue-800 dark:bg-blue-900/30 dark:text-blue-200'
            : 'border-neutral-300 text-neutral-700 hover:border-neutral-500 dark:border-neutral-700 dark:text-neutral-300'}`}>{name}</button>)}
      </div>
      {groups.length === 0 && <p role="status" className={hintClass}>No model matches. Try a shorter search.</p>}
      {groups.map(([title, list]) => <div key={title}>
        <h4 className="pb-2 pt-2 text-xs font-semibold text-neutral-700 dark:text-neutral-300">{title}</h4>
        {buttons(list)}
      </div>)}
    </section>
  </div>;
}
