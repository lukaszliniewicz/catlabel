import { CodeRenderCache } from '../utils/codeCache';

// Fewer dots for a bar are hard to print evenly, so scanners often miss the code.
const RELIABLE_DOTS = 2;
const QR_MARGIN = 1;

const loaders = { barcode: () => import('bwip-js'), qrcode: () => import('qrcode') };
const libraries = new Map();
const libraryFor = (type) => {
  if (!libraries.has(type)) {
    libraries.set(type, loaders[type]().then(module => module.default || module).catch(error => { libraries.delete(type); throw error; }));
  }
  return libraries.get(type);
};

const fromRows = (pixels, columns, rows) => ({ columns, rows, isFilled: (x, y) => Boolean(pixels[y * columns + x]) });

/** Work out the squares or the bars of a code, before any size is chosen. */
const encode = async (type, value, format) => {
  const library = await libraryFor(type);
  if (type === 'qrcode') {
    const { size, data } = library.create(value, {}).modules;
    const side = size + 2 * QR_MARGIN;
    return { columns: side, rows: side, isFilled: (x, y) => {
      const column = x - QR_MARGIN, row = y - QR_MARGIN;
      return column >= 0 && row >= 0 && column < size && row < size && Boolean(data[row * size + column]);
    } };
  }
  let symbols;
  try {
    symbols = library.raw({ bcid: format, text: value });
  } catch (error) {
    // Messages look like "bwipp.ean13badLength#6878: EAN-13 must be 12 or 13 digits".
    throw new Error(String(error.message || error).replace(/^\S*bwipp\.\S+:\s*/, ''), { cause: error });
  }
  const [symbol] = symbols;
  if (symbol.pixx && symbols.length === 1) return fromRows(symbol.pixs, symbol.pixx, symbol.pixy);
  if (!symbol.sbs || symbols.length > 1) throw new Error(`CatLabel cannot draw ${format} codes.`);
  const tops = Array.from(symbol.bhs, (height, index) => height + symbol.bbs[index]);
  const highest = Math.max(...tops), lowest = Math.min(...symbol.bbs);
  let x = 0;
  const bars = [];
  // Bars and spaces alternate. Only postal codes have bars of several heights.
  Array.from(symbol.sbs, Number).forEach((width, index) => {
    if (index % 2 === 0) bars.push({ x, width, top: (highest - tops[index / 2]) / (highest - lowest), bottom: (highest - symbol.bbs[index / 2]) / (highest - lowest) });
    x += width;
  });
  return { columns: x, bars };
};

const scaleFor = (code, width, height) => {
  const room = Math.min(width / code.columns, code.bars ? Infinity : height / code.rows);
  // Whole dots keep the bars in proportion, which scanners need more than width.
  return room >= 1 ? Math.floor(room) : room;
};

const draw = (code, width, height) => {
  const canvas = Object.assign(document.createElement('canvas'), { width, height });
  const context = canvas.getContext('2d');
  context.fillStyle = 'white'; context.fillRect(0, 0, width, height);
  context.fillStyle = 'black';
  const scale = scaleFor(code, width, height);
  const left = Math.floor((width - code.columns * scale) / 2);
  const fill = (x0, y0, x1, y1) => context.fillRect(Math.round(x0), Math.round(y0), Math.round(x1) - Math.round(x0), Math.round(y1) - Math.round(y0));
  if (code.bars) {
    for (const bar of code.bars) fill(left + bar.x * scale, bar.top * height, left + (bar.x + bar.width) * scale, bar.bottom * height);
  } else {
    const top = Math.floor((height - code.rows * scale) / 2);
    for (let y = 0; y < code.rows; y += 1) {
      for (let x = 0; x < code.columns; x += 1) {
        if (code.isFilled(x, y)) fill(left + x * scale, top + y * scale, left + (x + 1) * scale, top + (y + 1) * scale);
      }
    }
  }
  return canvas.toDataURL('image/png');
};

const pictures = new CodeRenderCache();

/** Draw a code for a box of this many dots, with edges that fall between the dots. */
export const renderCode = (type, value, format, width, height) => {
  const size = [width, height].map(side => Math.max(1, Math.round(side)));
  return pictures.getOrCreate(JSON.stringify([type, value, format, ...size]), async () => draw(await encode(type, value, format), ...size));
};

/** Say what keeps a code from being printed or scanned, if anything does. */
export const codeProblem = async (type, value, format, width, height) => {
  if (!value) return type === 'qrcode' ? 'A QR code needs some content.' : 'A barcode needs some content.';
  let code;
  try { code = await encode(type, value, format); } catch (error) { return error.message; }
  const fitting = scaleFor(code, width, height);
  if (fitting >= RELIABLE_DOTS) return '';
  return code.bars
    ? 'The bars are very thin and may not scan. Make the code wider or its content shorter.'
    : 'The squares are very small and may not scan. Make the code larger or its content shorter.';
};
