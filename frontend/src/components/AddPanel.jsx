import React, { lazy, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { Barcode, Calendar, Circle, Code, FileText, Image as ImageIcon, Minus, QrCode, Smile, Square, Type } from 'lucide-react';
import { useStore } from '../store';
import FileUploadButton from './FileUploadButton';
import LazyFeature from './LazyFeature';
import { headingClass, secondaryButton } from './styles';

const IconPicker = lazy(() => import('./IconPicker'));
const HtmlPickerModal = lazy(() => import('./HtmlPickerModal'));
const DateToolModal = lazy(() => import('./DateToolModal'));

const tileClass = 'flex min-h-18 flex-col items-center justify-center gap-2 border border-neutral-300 px-2 py-3 text-center text-sm hover:border-blue-700 hover:bg-blue-50 disabled:opacity-50 dark:border-neutral-700 dark:hover:border-blue-400 dark:hover:bg-blue-950';
const shape = (shapeType, height) => ({ type: 'shape', shapeType, width: 100, height, fill: 'black', stroke: 'transparent', strokeWidth: 2 });

function Tile({ icon: Icon, label, ...button }) {
  return <button type="button" className={tileClass} {...button}><Icon size={20} aria-hidden="true" />{label}</button>;
}

function Section({ title, isRow, children }) {
  if (isRow) return <div role="group" aria-label={title} className="flex gap-2 *:w-22">{children}</div>;
  return <section>
    <h3 className={`${headingClass} mb-2`}>{title}</h3>
    <div className="grid grid-cols-3 gap-2">{children}</div>
  </section>;
}

/** Say how the import of a picture or PDF goes. */
export function ImportStatus({ busy, message, error, cancel }) {
  if (!message && !error) return null;
  return <div className="space-y-2 text-sm">
    {error ? <p role="alert" className="text-red-800 dark:text-red-300">{error}</p> : <p role="status">{message}</p>}
    {busy && <button type="button" className={secondaryButton} onClick={cancel}>Cancel import</button>}
  </div>;
}

/** Everything that can go on a label, in one row if there is no room for more. */
export default function AddPanel({ mediaImport, isRow = false }) {
  const { insertItem, canvasWidth, canvasHeight } = useStore(useShallow(state => ({
    insertItem: state.insertItem, canvasWidth: state.canvasWidth, canvasHeight: state.canvasHeight
  })));
  const [dialog, setDialog] = useState(null);
  const close = () => setDialog(null);
  const add = item => { insertItem(item); close(); };
  const addText = () => add({
    type: 'text', text: 'Text', size: 24, weight: 700, font: useStore.getState().settings.default_font || 'RobotoCondensed.ttf',
    width: canvasWidth, height: 40, align: 'center', verticalAlign: 'middle', padding: 0
  });

  return <div className={isRow ? 'space-y-2' : 'space-y-6'}>
    <ImportStatus {...mediaImport} />
    <div className={isRow ? 'flex gap-2 overflow-x-auto pb-2' : 'space-y-6'}>
    <Section title="Text" isRow={isRow}>
      <Tile icon={Type} label="Text" onClick={addText} />
      <Tile icon={Calendar} label="Date" onClick={() => setDialog('date')} />
    </Section>
    <Section title="Codes" isRow={isRow}>
      <Tile icon={Barcode} label="Barcode" onClick={() => add({ type: 'barcode', data: '123456789', barcode_type: 'code128', width: 300, height: 80 })} />
      <Tile icon={QrCode} label="QR code" onClick={() => add({ type: 'qrcode', data: 'https://example.com', width: 120, height: 120 })} />
    </Section>
    <Section title="Pictures" isRow={isRow}>
      <FileUploadButton label="Image" accept="image/*" disabled={mediaImport.busy} onChange={mediaImport.importImage} className={tileClass}><ImageIcon size={20} aria-hidden="true" />Image</FileUploadButton>
      <FileUploadButton label="PDF" accept="application/pdf" disabled={mediaImport.busy} onChange={mediaImport.importPdf} className={tileClass}><FileText size={20} aria-hidden="true" />PDF</FileUploadButton>
      <Tile icon={Smile} label="Icon" onClick={() => setDialog('icon')} />
    </Section>
    <Section title="Shapes" isRow={isRow}>
      <Tile icon={Square} label="Rectangle" onClick={() => add(shape('rect', 100))} />
      <Tile icon={Circle} label="Ellipse" onClick={() => add(shape('circle', 100))} />
      <Tile icon={Minus} label="Line" onClick={() => add(shape('line', 4))} />
    </Section>
    <Section title="Advanced" isRow={isRow}>
      <Tile icon={Code} label="HTML" onClick={() => setDialog('html')} />
    </Section>
    </div>
    {dialog === 'icon' && <LazyFeature label="icon picker" onClose={close}><IconPicker onClose={close} onSelect={src => add({ type: 'image', src, width: 100, height: 100 })} /></LazyFeature>}
    {dialog === 'html' && <LazyFeature label="HTML editor" onClose={close}><HtmlPickerModal onClose={close} onSelect={html => add({ type: 'html', html, width: canvasWidth, height: canvasHeight })} /></LazyFeature>}
    {dialog === 'date' && <LazyFeature label="date tool" onClose={close}><DateToolModal onClose={close} /></LazyFeature>}
  </div>;
}
