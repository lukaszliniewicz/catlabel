import resourceLimits from '../../../catlabel/data/resource_limits.json';
import { findVariables } from '../domain/variables';

export const MAX_BATCH_RECORDS = resourceLimits.max_batch_records;
export const MAX_PRINT_JOBS = resourceLimits.max_print_jobs;
export const MAX_PRINT_COPIES = resourceLimits.max_print_copies;
export const MAX_RENDER_PIXELS = resourceLimits.max_render_pixels;

const limitError = (kind, count, limit) => new RangeError(
  `${kind} would create ${count.toLocaleString()} entries; the safety limit is ${limit.toLocaleString()}.`
);

/** Combine all values. A variable without any keeps what the only row of data has, or stays blank. */
export const buildBatchMatrix = (matrixDefinition, records = [], limit = MAX_BATCH_RECORDS) => {
  const keys = Object.keys(matrixDefinition || {});
  if (keys.length === 0) return [{}];
  const only = records.length === 1 ? records[0] : {};

  const valuesByKey = keys.map((key) => {
    const values = String(matrixDefinition[key] || '')
      .split(',')
      .map((value) => value.trim())
      .filter(Boolean);
    return values.length > 0 ? values : [only[key] ?? ''];
  });

  const combinationCount = valuesByKey.reduce((count, values) => {
    const nextCount = count * values.length;
    if (!Number.isSafeInteger(nextCount) || nextCount > limit) {
      throw limitError('This matrix', nextCount, limit);
    }
    return nextCount;
  }, 1);

  if (combinationCount > limit) {
    throw limitError('This matrix', combinationCount, limit);
  }

  return keys.reduce((rows, key, index) => (
    rows.flatMap((row) => valuesByKey[index].map((value) => ({ ...row, [key]: value })))
  ), [{}]);
};

/** Number the rows of data, and add as many as the numbers need. A single row is repeated with all its values. */
export const buildBatchSequence = (definition, existing = [], limit = MAX_BATCH_RECORDS) => {
  const { varName, start, end, prefix = '', suffix = '', padding = 0 } = definition || {};
  if (!String(varName || '').trim()) return [{}];

  const sequenceStart = Number.parseInt(start, 10) || 0;
  const sequenceEnd = Number.parseInt(end, 10) || 0;
  const count = Math.abs(sequenceEnd - sequenceStart) + 1;
  if (count > limit) throw limitError('This sequence', count, limit);

  const pad = Math.max(0, Number.parseInt(padding, 10) || 0);
  const step = sequenceStart <= sequenceEnd ? 1 : -1;
  const values = [];

  for (
    let value = sequenceStart;
    step > 0 ? value <= sequenceEnd : value >= sequenceEnd;
    value += step
  ) {
    values.push(`${prefix}${String(value).padStart(pad, '0')}${suffix}`);
  }

  const name = String(varName).trim();
  const blank = existing.length === 1 ? existing[0] : Object.fromEntries(existing.flatMap(Object.keys).map(key => [key, '']));
  return Array.from({ length: Math.max(values.length, existing.length) }, (_, index) => ({
    ...(existing[index] ?? blank), ...(index < values.length ? { [name]: values[index] } : {})
  }));
};

export const getPrintJobCount = ({ records = 1, copies = 1, pages = 1 } = {}) => (
  Math.max(1, Number(records) || 1)
  * Math.max(1, Number(copies) || 1)
  * Math.max(1, Number(pages) || 1)
);

export const getRenderPixelCount = ({ width = 1, height = 1, jobs = 1 } = {}) => (
  Math.max(1, Number(width) || 1)
  * Math.max(1, Number(height) || 1)
  * Math.max(1, Number(jobs) || 1)
);

const collectTemplateText = (item) => {
  if (!item) return [];
  return [
    item.text,
    item.title,
    item.subtitle,
    item.data,
    item.html,
    item.custom_html,
    ...Object.values(item.params || {}),
    ...(item.children || []).flatMap(collectTemplateText)
  ].filter((value) => value !== null && value !== undefined);
};

export const extractTemplateVariables = ({ items = [], pageLayouts = [] } = {}) => {
  const values = [
    ...(Array.isArray(items) ? items : []).flatMap(collectTemplateText),
    ...(Array.isArray(pageLayouts) ? pageLayouts : []).flatMap((layout) => [
      layout?.htmlContent,
      ...Object.values(layout?.activeTemplate?.params || {})
    ])
  ];

  return [...new Set(values.flatMap(findVariables))];
};

export const LEGACY_ENCODINGS = [
  { value: 'windows-1250', label: 'Central European (Windows-1250)' },
  { value: 'windows-1252', label: 'Western European (Windows-1252)' }
];
const CENTRAL_EUROPEAN = new Set(['bs', 'cs', 'hr', 'hu', 'pl', 'ro', 'sk', 'sl', 'sq']);

/** Excel often saves CSV in an old regional encoding, which a file does not name. */
export const decodeCsv = (bytes, language = navigator.language) => {
  const [first, second] = new Uint8Array(bytes);
  const wide = first === 0xff && second === 0xfe ? 'utf-16le' : first === 0xfe && second === 0xff ? 'utf-16be' : null;
  if (wide) return { text: new TextDecoder(wide).decode(bytes), encoding: wide };
  try {
    return { text: new TextDecoder('utf-8', { fatal: true }).decode(bytes), encoding: 'utf-8' };
  } catch {
    const central = CENTRAL_EUROPEAN.has(String(language).slice(0, 2).toLowerCase());
    const encoding = central ? 'windows-1250' : 'windows-1252';
    return { text: new TextDecoder(encoding).decode(bytes), encoding };
  }
};

/**
 * Choose the separator that splits the first rows as often as the header. If several do,
 * or none, take the most frequent one. Without any, the file is a single column.
 */
const findSeparator = (text) => {
  const [header, ...rows] = text.replace(/"(?:[^"]|"")*"/g, '').split(/[\r\n]+/).filter(line => line.trim()).slice(0, 6);
  const count = (line, separator) => line.split(separator).length - 1;
  // On a tie the commas belong to the names, as in "Price, EUR;Weight".
  const [best] = [';', '\t', ',']
    .map(separator => ({ separator, columns: count(header || '', separator) }))
    .filter(({ columns }) => columns > 0)
    .map(choice => ({ ...choice, fits: rows.every(row => count(row, choice.separator) === choice.columns) }))
    .sort((left, right) => right.fits - left.fits || right.columns - left.columns);
  return best?.separator ?? null;
};

const parseCsvRows = (input) => {
  const text = String(input || '').replace(/^\uFEFF/, '');
  const separator = findSeparator(text);
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;

  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    const nextChar = text[index + 1];

    if (quoted) {
      if (char === '"' && nextChar === '"') {
        field += '"';
        index += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        field += char;
      }
      continue;
    }

    if (char === '"' && field.length === 0) {
      quoted = true;
    } else if (char === separator) {
      row.push(field);
      field = '';
    } else if (char === '\n' || char === '\r') {
      if (char === '\r' && nextChar === '\n') index += 1;
      row.push(field);
      if (row.some((value) => value.trim() !== '')) rows.push(row);
      row = [];
      field = '';
    } else {
      field += char;
    }
  }

  if (quoted) throw new Error('The CSV contains an unterminated quoted field.');
  row.push(field);
  if (row.some((value) => value.trim() !== '')) rows.push(row);
  return rows;
};

export const parseCsvRecords = (input, limit = MAX_BATCH_RECORDS) => {
  const rows = parseCsvRows(input);
  if (rows.length === 0) return { headers: [], records: [] };

  const headers = rows[0].map((header) => header.trim());
  while (headers.length > 1 && !headers.at(-1)) headers.pop();
  if (headers.some((header) => !header)) {
    throw new Error('Every CSV column must have a non-empty header.');
  }
  if (new Set(headers).size !== headers.length) {
    throw new Error('CSV column headers must be unique.');
  }

  const dataRows = rows.slice(1);
  if (dataRows.length > limit) throw limitError('This CSV', dataRows.length, limit);

  dataRows.forEach((values, index) => {
    if (values.slice(headers.length).some((value) => value.trim())) {
      throw new Error(`Row ${index + 2} has more values than there are columns. Put quotes around a value that contains the separator.`);
    }
  });

  const records = dataRows.map((values) => Object.fromEntries(
    headers.map((header, index) => [header, values[index]?.trim() || ''])
  ));
  return { headers, records };
};

const comparable = (name) => name.normalize('NFC').toLocaleLowerCase().replace(/[\s_-]+/g, '');

/** Pair each variable with the column of the same name, whatever its case and spacing. */
export const matchColumns = (variables, headers) => Object.fromEntries(variables.map((variable) => [
  variable,
  headers.includes(variable) ? variable
    : headers.find((header) => comparable(header) === comparable(variable)) ?? ''
]));

/** Rename the chosen columns to their variables, keep the others and leave skipped variables blank. */
export const renameColumns = (records, mapping) => {
  const renamed = new Set(Object.values(mapping).filter(Boolean));
  return records.map((record) => ({
    ...Object.fromEntries(Object.entries(record).filter(([header]) => !renamed.has(header))),
    ...Object.fromEntries(Object.entries(mapping).map(([variable, header]) => [variable, header ? record[header] : '']))
  }));
};
