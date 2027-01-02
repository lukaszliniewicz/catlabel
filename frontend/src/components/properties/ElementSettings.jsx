import React, { lazy, useId, useState } from 'react';
import { AlignCenter, Bold, Italic, MoveHorizontal, Underline } from 'lucide-react';
import { buildElementChange, fitElementWidth } from '../../domain/elementEditing';
import { centreItem } from '../../domain/geometry';
import { useStore } from '../../store';
import { MAX_PRINT_COPIES } from '../../utils/batchData';
import { formatHtml } from '../../utils/formatHtml';
import { Field } from '../Dialog';
import LazyFeature from '../LazyFeature';
import { MmScrubberInput, NumberField, ScrubberInput } from '../NumericInput';
import SettingsSection from '../SettingsSection';
import { hintClass, inputClass, labelClass, secondaryButton } from '../styles';
import CodeCheck from './CodeCheck';
import FontField from './FontField';

const IconPicker = lazy(() => import('../IconPicker'));

const COLOURS = { black: 'Black', white: 'White' };
const toolButton = `${secondaryButton} flex flex-1 items-center justify-center gap-2 !px-2`;

function Choice({ label, options, ...select }) {
  return <Field label={label} className="min-w-0 flex-1">
    <select className={inputClass} {...select}>{Object.entries(options).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select>
  </Field>;
}

function Check({ label, ...input }) {
  return <label className="flex min-h-9 cursor-pointer items-center gap-3 text-sm"><input type="checkbox" className="size-4 accent-blue-700" {...input} />{label}</label>;
}

function TextSettings({ item, change, update }) {
  const defaultFont = useStore(state => state.settings?.default_font);
  const styles = [[Bold, 'Bold', item.weight >= 700, { weight: item.weight >= 700 ? 400 : 700 }],
    [Italic, 'Italic', Boolean(item.italic), { italic: !item.italic }], [Underline, 'Underline', Boolean(item.underline), { underline: !item.underline }]];
  return <>
    <Field label="Content"><textarea name="text" value={item.text} onChange={change} className={inputClass} rows={3} /></Field>
    <SettingsSection title="Style">
      <FontField label="Font" name="font" value={item.font || defaultFont} onChange={font => update({ font })} />
      <div className="flex gap-2">
        {styles.map(([Icon, label, isOn, patch]) => <button key={label} type="button" title={label} aria-label={label} aria-pressed={isOn} onClick={() => update(patch)}
          className={`grid min-h-11 flex-1 place-items-center border ${isOn ? 'border-blue-600 bg-blue-50 text-blue-800 dark:bg-blue-950 dark:text-blue-200' : 'border-neutral-300 hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800'}`}><Icon size={16} /></button>)}
      </div>
      <div className="flex gap-3">
        <ScrubberInput name="size" label="Font size" value={item.size} onChange={change} />
        <ScrubberInput name="lineHeight" label="Line height" step={0.05} dragMultiplier={0.01} value={item.lineHeight ?? (String(item.text || '').includes('\n') ? 1.15 : 1)} onChange={change} />
        <ScrubberInput name="padding" label="Padding" value={item.padding ?? 0} onChange={change} />
      </div>
      <div>
        <Check label="Fit to box" name="fit_to_width" checked={item.fit_to_width || false} onChange={change} />
        {item.fit_to_width && <Check label="Each row of data gets its own size" checked={item.batch_scale_mode === 'individual'}
          onChange={event => update({ batch_scale_mode: event.target.checked ? 'individual' : 'uniform' })} />}
        <Check label="Keep on one line" name="no_wrap" checked={item.no_wrap || false} onChange={change} />
      </div>
      <div className="flex gap-3">
        <Choice label="Across" name="align" value={item.align || 'center'} onChange={change} options={{ left: 'Left', center: 'Centre', right: 'Right' }} />
        <Choice label="Down" name="verticalAlign" value={item.verticalAlign || 'middle'} onChange={change} options={{ top: 'Top', middle: 'Middle', bottom: 'Bottom' }} />
      </div>
      <div className="flex gap-3">
        <Choice label="Colour" name="color" value={item.color || (item.invert ? 'white' : 'black')} onChange={change} options={COLOURS} />
        <Choice label="Background" name="bgColor" value={item.bgColor || (item.invert ? 'black' : item.bg_white ? 'white' : 'transparent')} onChange={change} options={{ transparent: 'None', ...COLOURS }} />
      </div>
    </SettingsSection>
  </>;
}

function IconTextSettings({ item, change, update }) {
  const [session, setSession] = useState(null);
  return <>
    <Field label="Content"><input type="text" name="text" value={item.text} onChange={change} className={inputClass} /></Field>
    <button type="button" onClick={() => setSession(useStore.getState().documentSessionId)} className={`${secondaryButton} w-full`}>Change icon</button>
    <SettingsSection title="Style">
      <Check label="Fit to box" name="fit_to_width" checked={item.fit_to_width || false} onChange={change} />
      <div className="flex gap-3">
        <ScrubberInput name="size" label="Font size" value={Number(item.size || 0)} onChange={change} />
        <ScrubberInput name="weight" label="Weight" value={item.weight || 700} onChange={change} />
        <MmScrubberInput name="icon_size" label="Icon" value={Number(item.icon_size || 0)} onChange={change} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        {[['icon_x', 'Icon X'], ['icon_y', 'Icon Y'], ['text_x', 'Text X'], ['text_y', 'Text Y']].map(([name, label]) =>
          <MmScrubberInput key={name} name={name} min={-Infinity} label={label} value={Math.round(item[name])} onChange={change} />)}
      </div>
    </SettingsSection>
    {session !== null && <LazyFeature label="icon picker" onClose={() => setSession(null)}><IconPicker onClose={() => setSession(null)} onSelect={source => {
      // The same id may belong to an element of another design by now.
      if (useStore.getState().documentSessionId === session) update({ icon_src: source });
      setSession(null);
    }} /></LazyFeature>}
  </>;
}

function HtmlSettings({ item, change, update }) {
  const defaultFont = useStore(state => state.settings?.default_font);
  const id = useId();
  const tidyUp = () => formatHtml(item.html || '', state => state.items.find(candidate => candidate.id === item.id)?.html || '', html => update({ html }));
  return <>
    <div>
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={id} className={labelClass}>Content</label>
        <button type="button" onClick={tidyUp} className="min-h-11 text-sm font-medium underline underline-offset-2">Tidy up</button>
      </div>
      <textarea id={id} name="html" value={item.html || ''} onChange={change} spellCheck={false} className={`${inputClass} font-mono`} rows={8} />
    </div>
    <FontField label="Font" name="font" value={item.font || defaultFont} onChange={font => update({ font })} />
  </>;
}

function QrCodeSettings({ item, change }) {
  return <div>
    <Field label="Content"><textarea name="data" value={item.data} onChange={change} className={inputClass} rows={3} /></Field>
    <CodeCheck item={item} />
  </div>;
}

function BarcodeSettings({ item, change }) {
  return <>
    <div>
      <Field label="Content"><input type="text" name="data" value={item.data} onChange={change} className={inputClass} /></Field>
      <CodeCheck item={item} />
    </div>
    <Choice label="Type" name="barcode_type" value={item.barcode_type} onChange={change} options={{ code128: 'Code 128', code39: 'Code 39', ean13: 'EAN-13' }} />
    {!item.rotation && <button type="button" onClick={() => useStore.getState().addBarcodeText(item.id)} className={`${secondaryButton} w-full`}>Add the number below</button>}
  </>;
}

function ShapeSettings({ item, change }) {
  return <SettingsSection title="Style">
    <div className="flex gap-3">
      <Choice label="Fill" name="fill" value={item.fill} onChange={change} options={{ ...COLOURS, transparent: 'None' }} />
      <Choice label="Outline" name="stroke" value={item.stroke} onChange={change} options={{ transparent: 'None', ...COLOURS }} />
      <ScrubberInput name="strokeWidth" label="Thickness" value={item.strokeWidth || 0} onChange={change} />
    </div>
  </SettingsSection>;
}

const CONTENT = { text: TextSettings, icon_text: IconTextSettings, html: HtmlSettings, qrcode: QrCodeSettings, barcode: BarcodeSettings, shape: ShapeSettings };
/** The sizes that can be typed. A QR code is square, and a group is scaled as a whole. */
const SIZES = { group: [], cut_line_indicator: [], icon_text: [], qrcode: [['width', 'Size']] };
const BOTH_SIZES = [['width', 'Width'], ['height', 'Height']];

function Position({ item, change, update }) {
  const { canvasWidth, canvasHeight, moveItemZ, ungroupSelected, fitGroupToWidth } = useStore.getState();
  const isGroup = item.type === 'group';
  return <SettingsSection title="Position and size">
    <div className="grid grid-cols-3 gap-3">
      <MmScrubberInput name="x" min={-Infinity} label="X" value={Number(item.x) || 0} onChange={change} />
      <MmScrubberInput name="y" min={-Infinity} label="Y" value={Number(item.y) || 0} onChange={change} />
      <ScrubberInput name="rotation" min={-Infinity} step={1} label="Angle (°)" value={Math.round(item.rotation || 0)} onChange={change} />
    </div>
    <div className="flex gap-3">
      {(SIZES[item.type] || BOTH_SIZES).map(([name, label]) => <MmScrubberInput key={name} name={name} label={label} value={Number(item[name]) || 0} onChange={change} />)}
    </div>
    <div className="flex gap-2">
      <button type="button" onClick={() => update(centreItem(item, canvasWidth, canvasHeight))} className={toolButton}><AlignCenter size={16} aria-hidden="true" />Centre</button>
      <button type="button" onClick={() => isGroup ? fitGroupToWidth() : update(fitElementWidth(item, canvasWidth))} className={toolButton}><MoveHorizontal size={16} aria-hidden="true" />Full width</button>
    </div>
    <div className="flex gap-2">
      <button type="button" onClick={() => moveItemZ('up')} className={toolButton}>Forwards</button>
      <button type="button" onClick={() => moveItemZ('down')} className={toolButton}>Backwards</button>
    </div>
    {isGroup && <button type="button" onClick={ungroupSelected} className={`${secondaryButton} w-full`}>Ungroup</button>}
  </SettingsSection>;
}

function Repeat({ item }) {
  const [copies, setCopies] = useState(1);
  const [gap, setGap] = useState(10);
  return <div>
    <div className="flex items-end gap-3">
      <Field label="Copies" className="flex-1"><NumberField min={1} max={MAX_PRINT_COPIES} value={copies} onCommit={next => setCopies(Math.round(next))} className={inputClass} /></Field>
      <Field label="Gap (mm)" className="flex-1"><NumberField min={0} value={gap} onCommit={setGap} className={inputClass} /></Field>
      <button type="button" onClick={() => useStore.getState().duplicateItem(item.id, copies, gap)} className={secondaryButton}>Repeat</button>
    </div>
    <p className={hintClass}>Places copies one below the other.</p>
  </div>;
}

/** The settings of one element: what it says, how it looks and where it is. */
export default function ElementSettings({ item }) {
  const { updateItem, deleteItem } = useStore.getState();
  const update = patch => updateItem(item.id, patch);
  const change = event => {
    const patch = buildElementChange(item, event.target);
    // A size of one's own and one that follows the box exclude each other.
    if (patch) update('size' in patch || 'icon_size' in patch ? { ...patch, fit_to_width: false } : patch);
  };
  const Content = CONTENT[item.type];
  return <>
    {Content && <Content item={item} change={change} update={update} />}
    <Position item={item} change={change} update={update} />
    <div>
      <SettingsSection title="Lines around it" isFolded>
        <div className="flex gap-3">
          <Choice label="Lines" name="border_style" value={item.border_style || 'none'} onChange={change}
            options={{ none: 'None', box: 'All around', top: 'Top', bottom: 'Bottom', cut_line: 'Dashed, to cut along' }} />
          <ScrubberInput name="border_thickness" label="Thickness" value={item.border_thickness || 4} onChange={change} />
        </div>
      </SettingsSection>
      <SettingsSection title="Repeat" isFolded><Repeat item={item} /></SettingsSection>
    </div>
    <button type="button" onClick={() => deleteItem(item.id)} className={`${secondaryButton} w-full border-red-300 text-red-700 dark:border-red-800 dark:text-red-400`}>Delete</button>
  </>;
}
