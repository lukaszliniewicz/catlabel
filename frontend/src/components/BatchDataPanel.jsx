import React, { lazy, memo, useState } from 'react';
import { FileSpreadsheet, Plus, Trash2 } from 'lucide-react';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../store';
import { extractTemplateVariables } from '../utils/batchData';
import LazyFeature from './LazyFeature';
import { Field } from './Dialog';
import { hintClass, inputClass, primaryButton, secondaryButton } from './styles';

const BatchPrintModal = lazy(() => import('./BatchPrintModal'));

const MODES = [['table', 'Table'], ['sequence', 'Numbers'], ['matrix', 'Combinations']];
const iconButton = 'grid size-11 shrink-0 place-items-center text-neutral-600 hover:text-red-700 dark:text-neutral-300 dark:hover:text-red-300';

/** The variables of the design, and the columns that the data has besides. */
const columnsOf = ({ items, pageLayouts, batchRecords }) =>
  [...new Set([...extractTemplateVariables({ items, pageLayouts }), ...batchRecords.flatMap(record => Object.keys(record || {}))])];

/** A column may have any name, even one that every object answers to, such as "constructor". */
const valueIn = (values, name) => (Object.hasOwn(values, name) && values[name]) || '';

/** A row of its own, so that typing in one does not draw the other 999 again. */
const Row = memo(function Row({ record, index, columns }) {
  const { updateBatchRecord, removeBatchRecord } = useStore.getState();
  return <tr className="border-t border-neutral-200 dark:border-neutral-800">
    <th scope="row" className="px-2 text-right text-xs font-normal tabular-nums text-neutral-600 dark:text-neutral-400">{index + 1}</th>
    {columns.map(name => <td key={name} className="border-l border-neutral-200 p-0 dark:border-neutral-800">
      <input type="text" aria-label={`Row ${index + 1}, ${name}`} value={valueIn(record, name)}
        onChange={event => updateBatchRecord(index, { ...record, [name]: event.target.value })}
        className="min-h-11 w-full min-w-24 bg-transparent px-2 text-sm focus:outline-2 focus:-outline-offset-2 focus:outline-blue-600" />
    </td>)}
    <td className="border-l border-neutral-200 p-0 dark:border-neutral-800">
      <button type="button" aria-label={`Remove row ${index + 1}`} onClick={() => removeBatchRecord(index)} className={iconButton}><Trash2 size={14} /></button>
    </td>
  </tr>;
});

function DataTable({ columns }) {
  const records = useStore(state => state.batchRecords);
  const addRow = () => useStore.getState().addBatchRecord(Object.fromEntries(columns.map(name => [name, ''])));
  return <div className="border border-neutral-300 dark:border-neutral-700">
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="bg-neutral-100 dark:bg-neutral-900"><tr>
          <th className="w-8 p-2"><span className="sr-only">Row</span></th>
          {columns.map(name => <th key={name} scope="col" className="border-l border-neutral-200 p-2 font-semibold dark:border-neutral-800">{name}</th>)}
          <th className="w-11 border-l border-neutral-200 dark:border-neutral-800"><span className="sr-only">Remove</span></th>
        </tr></thead>
        <tbody>{records.map((record, index) => <Row key={index} record={record} index={index} columns={columns} />)}</tbody>
      </table>
    </div>
    <button type="button" onClick={addRow} className="flex min-h-11 w-full items-center justify-center gap-2 border-t border-neutral-300 text-sm font-medium hover:bg-neutral-100 dark:border-neutral-700 dark:hover:bg-neutral-800">
      <Plus size={16} aria-hidden="true" /> Add a row
    </button>
  </div>;
}

function Combinations({ columns, values, setValues, onDone }) {
  const isEmpty = !columns.some(name => valueIn(values, name).replace(/,/g, '').trim());
  const generate = event => {
    event.preventDefault();
    if (useStore.getState().generateBatchMatrix(Object.fromEntries(columns.map(name => [name, valueIn(values, name)])))) onDone();
  };
  return <form onSubmit={generate} className="space-y-3">
    <p className={hintClass}>List the values of each variable with commas between them. You get a row for every combination, in place of the rows you have.</p>
    {columns.map(name => <Field key={name} label={name}>
      <input type="text" value={valueIn(values, name)} onChange={event => setValues({ ...values, [name]: event.target.value })} placeholder="red, green, blue" className={inputClass} />
    </Field>)}
    <button type="submit" disabled={isEmpty} className={`${primaryButton} w-full`}>Create rows</button>
  </form>;
}

const SEQUENCE = [['start', 'From', 'number'], ['end', 'To', 'number'], ['prefix', 'Text before', 'text'], ['suffix', 'Text after', 'text']];

function Sequence({ columns, sequence, setSequence, onDone }) {
  const change = name => event => setSequence({ ...sequence, [name]: event.target.value });
  const generate = event => {
    event.preventDefault();
    if (useStore.getState().generateBatchSequence(sequence)) onDone();
  };
  return <form onSubmit={generate} className="space-y-3">
    <p className={hintClass}>Number your rows, for example for asset tags. Other columns keep their values, and rows are added if there are not enough.</p>
    <Field label="Variable">
      <select value={sequence.varName} onChange={change('varName')} className={inputClass}>
        <option value="" disabled>Choose one</option>
        {columns.map(name => <option key={name}>{name}</option>)}
      </select>
    </Field>
    <div className="grid grid-cols-2 gap-3">
      {SEQUENCE.map(([name, label, type]) => <Field key={name} label={label}><input type={type} value={sequence[name]} onChange={change(name)} className={inputClass} /></Field>)}
      <Field label="Digits at least"><input type="number" min={0} max={10} value={sequence.padding} onChange={change('padding')} className={inputClass} /></Field>
    </div>
    <button type="submit" disabled={!sequence.varName} className={`${primaryButton} w-full`}>Create numbers</button>
  </form>;
}

/** The rows of data that fill the variables of a design. */
export default function BatchDataPanel() {
  const columns = useStore(useShallow(columnsOf));
  const error = useStore(state => state.batchGenerationError);
  const [isImporting, setIsImporting] = useState(false);
  const [mode, setMode] = useState('table');
  const showTable = () => setMode('table');
  // Kept here, so that a look at the table does not empty the forms.
  const [values, setValues] = useState({});
  const [sequence, setSequence] = useState({ varName: '', start: 1, end: 10, prefix: '', suffix: '', padding: 3 });

  return <div className="space-y-4">
    <p className="text-sm leading-relaxed">Write <code>{'{{ name }}'}</code> in a text or code, and each row below fills it in. Every row prints a label.</p>
    {error && <div role="alert" className="flex items-start justify-between gap-3 border-l-2 border-red-500 pl-3 text-sm text-red-800 dark:text-red-300">
      <p>{error}</p>
      <button type="button" onClick={useStore.getState().clearBatchGenerationError} className="font-bold" aria-label="Dismiss batch error">×</button>
    </div>}
    <div className="flex gap-2">
      <button type="button" onClick={() => setIsImporting(true)} className={`${secondaryButton} flex flex-1 items-center justify-center gap-2`}><FileSpreadsheet size={16} aria-hidden="true" /> Import CSV</button>
      <button type="button" onClick={() => useStore.getState().setBatchRecords([Object.fromEntries(columns.map(name => [name, '']))])} className={secondaryButton}>Clear all</button>
    </div>
    {columns.length === 0
      ? <p className="border border-dashed border-neutral-400 p-4 text-sm text-neutral-700 dark:text-neutral-300">This design has no variables yet.</p>
      : <>
        <div role="group" aria-label="Fill in by" className="flex border border-neutral-300 dark:border-neutral-700">
          {MODES.map(([value, label]) => <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)}
            className={`min-h-11 flex-1 px-2 text-sm ${mode === value ? 'bg-blue-50 font-semibold text-blue-800 dark:bg-blue-950 dark:text-blue-200' : 'hover:bg-neutral-100 dark:hover:bg-neutral-800'}`}>{label}</button>)}
        </div>
        {mode === 'table' && <DataTable columns={columns} />}
        {mode === 'matrix' && <Combinations columns={columns} values={values} setValues={setValues} onDone={showTable} />}
        {mode === 'sequence' && <Sequence columns={columns} sequence={sequence} setSequence={setSequence} onDone={showTable} />}
      </>}
    {isImporting && <LazyFeature label="batch import" onClose={() => setIsImporting(false)}><BatchPrintModal onClose={() => setIsImporting(false)} /></LazyFeature>}
  </div>;
}
