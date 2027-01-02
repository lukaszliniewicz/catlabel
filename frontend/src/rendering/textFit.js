import Konva from 'konva';
import { fontFamily } from '../domain/fonts';
import { applyVars } from '../domain/variables';

const SMALLEST = 6, LARGEST = 800;
const SAMPLE = 100;
// Slanted letters reach this far beyond the width that the browser reports.
const ITALIC_REACH = 0.15;

let node;
let widths = new Map();
let sizes = new Map();
let fitted = new WeakMap();

/** Measure everything again, because a font has loaded since. */
export const forgetMeasurements = () => {
  widths = new Map(); sizes = new Map(); fitted = new WeakMap();
};

const remember = (cache, key, limit, work) => {
  if (cache.has(key)) return cache.get(key);
  const value = work();
  if (cache.size >= limit) cache.delete(cache.keys().next().value);
  cache.set(key, value);
  return value;
};

const layOut = (attributes) => {
  node ??= new Konva.Text({});
  return node.setAttrs({ width: undefined, lineHeight: 1, wrap: 'none', ...attributes });
};

const textStyle = (item, defaultFont) => ({
  fontFamily: fontFamily(item.font, defaultFont),
  fontStyle: [item.italic ? 'italic' : '', item.weight || 700].filter(Boolean).join(' ')
});

const sampleWidth = (text, style) => remember(widths, `${style.fontStyle}|${style.fontFamily}|${text}`, 20_000,
  () => layOut({ text, fontSize: SAMPLE, ...style }).getTextWidth() / SAMPLE);

/** Find the largest font size at which each of the texts fits into the box of an element. */
const textSize = (item, texts, defaultFont) => {
  const padding = Number(item.padding) || 0;
  const width = Math.max(10, (Number(item.width) || 100) - 2 * padding);
  const height = Math.max(10, (Number(item.height) || 50) - 2 * padding);
  const style = textStyle(item, defaultFont);
  const reach = item.italic ? ITALIC_REACH : 0;
  const key = JSON.stringify([texts, width, height, style, item.lineHeight, Boolean(item.no_wrap)]);
  return remember(sizes, key, 500, () => {
    const candidates = texts.map(text => {
      const lines = text.split('\n');
      const lineHeight = item.lineHeight ?? (lines.length > 1 ? 1.15 : 1);
      const longest = pieces => Math.max(...pieces.map(piece => sampleWidth(piece, style)));
      const unbroken = longest(item.no_wrap ? lines : text.split(/\s+/)) + reach;
      const limit = Math.min(LARGEST, width / unbroken, height / (lines.length * lineHeight));
      // Wrapped text covers the box, so its area tells how large it can be.
      const whole = lines.reduce((sum, line) => sum + sampleWidth(line, style), 0);
      return { text, lineHeight, limit, guess: item.no_wrap ? limit : Math.min(limit, Math.sqrt(width * height / (whole * lineHeight || 1))) };
    }).sort((a, b) => a.guess - b.guess);

    const fits = ({ text, lineHeight }, size) => {
      const laidOut = layOut({ text, lineHeight, fontSize: size, ...style, ...(item.no_wrap ? {} : { width, wrap: 'word' }) });
      return laidOut.getTextWidth() + reach * size <= width && laidOut.textArr.length * lineHeight * size <= height;
    };
    let size = LARGEST;
    for (const candidate of candidates) {
      let high = Math.min(size, candidate.limit);
      if (high < SMALLEST || fits(candidate, high)) { size = Math.max(SMALLEST, high); continue; }
      let low = SMALLEST;
      while (high - low > 0.1) {
        const middle = (low + high) / 2;
        if (fits(candidate, middle)) low = middle; else high = middle;
      }
      size = low;
    }
    return Math.floor(size * 10) / 10;
  });
};

/** Scale the icon and its text together, which stand side by side. */
const fitIconText = (item, texts, defaultFont) => {
  const width = Number(item.width) || 100, height = Number(item.height) || 50;
  const ratio = item.icon_size / item.size;
  if (!Number.isFinite(ratio)) return item;
  const style = textStyle({ ...item, italic: false }, defaultFont);
  const scale = Math.min(height / Math.max(ratio, 1), ...texts.map(text => width / (ratio + 0.08 + sampleWidth(text, style))));
  const size = Math.floor(scale * 10) / 10, iconSize = Math.floor(ratio * scale * 10) / 10;
  const tallest = Math.max(size, iconSize);
  return { ...item, size, icon_size: iconSize, icon_y: (tallest - iconSize) / 2,
    text_x: iconSize + Math.max(4, size * 0.08), text_y: tallest / 2 - size * 0.71 / 2 };
};

const fitItem = (item, records, defaultFont) => {
  const children = item.children && fitTexts(item.children, records, defaultFont);
  if (children && children !== item.children) return { ...item, children };
  if (!item.fit_to_width || item.batch_scale_mode === 'individual') return item;
  const texts = [...new Set(records.map(record => applyVars(item.text, record)))].filter(Boolean);
  if (!texts.length) return item;
  if (item.type === 'icon_text') return fitIconText(item, texts, defaultFont);
  const size = item.type === 'text' ? textSize(item, texts, defaultFont) : item.size;
  return size === item.size ? item : { ...item, size };
};

/** Give text that follows its box the size that suits every row. Returns the same list if nothing changes. */
export const fitTexts = (items, batchRecords, defaultFont) => {
  const records = batchRecords?.length ? batchRecords : [{}];
  const isDone = item => {
    const done = fitted.get(item);
    return done && done.records === batchRecords && done.defaultFont === defaultFont;
  };
  const next = items.map(item => {
    if (isDone(item)) return item;
    const result = fitItem(item, records, defaultFont);
    fitted.set(result, { records: batchRecords, defaultFont });
    return result;
  });
  return next.some((item, index) => item !== items[index]) ? next : items;
};

/** The size for one row, for text that is fitted row by row. */
export const fitText = (item, text, defaultFont) => text ? textSize(item, [text], defaultFont) : item.size;
