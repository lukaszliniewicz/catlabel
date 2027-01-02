import type { SupportedPrinterModel } from './printer';

type Printer = Pick<SupportedPrinterModel, 'width_px' | 'label_width_px' | 'papers' | 'media_type' | 'dpi'>;

interface Canvas {
  canvasWidth: number;
  canvasHeight: number;
  isRotated: boolean;
  splitMode: boolean;
}

interface Preset {
  width_mm: number;
  height_mm: number;
  is_rotated: boolean;
  media_type: string;
}

/** What becomes of a label on its way to the print head. The server prints by the same rules. */
export type LabelFit =
  | { kind: 'fits' }
  | { kind: 'margins'; marginPx: number }
  | { kind: 'strips'; count: number }
  // Strips are on, but the paper does not allow them. The server refuses such a print.
  | { kind: 'blocked' }
  | { kind: 'shrinks'; scale: number; fitsTurned: boolean; canSplit: boolean };

const paperOf = (printer: Printer, paperKey?: string | null) => (
  printer.papers?.find(paper => paper.key === paperKey) ?? printer.papers?.[0]
);

export const printWidthPx = (printer: Printer, paperKey?: string | null): number => (
  paperOf(printer, paperKey)?.width_px ?? printer.width_px
);

/** The printable length of paper of a fixed size. A roll has none. */
export const printLengthPx = (printer: Printer, paperKey?: string | null): number | null => (
  paperOf(printer, paperKey)?.height_px ?? null
);

const widestLabelPx = (printer: Printer, paperKey?: string | null): number => (
  Math.max(printWidthPx(printer, paperKey), printer.label_width_px ?? 0)
);

/** Whether the width of a design runs along the roll. Some papers turn a label once more. */
export const isTurned = (isRotated: boolean, printer: Printer, paperKey?: string | null): boolean => (
  isRotated !== ((paperOf(printer, paperKey)?.rotation ?? 0) % 180 !== 0)
);

export function labelFit(canvas: Canvas, printer: Printer, paperKey?: string | null): LabelFit {
  const head = printWidthPx(printer, paperKey);
  const widest = widestLabelPx(printer, paperKey);
  const length = printLengthPx(printer, paperKey) ?? Infinity;
  const [across, along] = isTurned(canvas.isRotated, printer, paperKey)
    ? [canvas.canvasHeight, canvas.canvasWidth] : [canvas.canvasWidth, canvas.canvasHeight];
  const canSplit = printer.media_type !== 'pre-cut' && length === Infinity && across > widest;
  if (canvas.splitMode && across > widest) return canSplit ? { kind: 'strips', count: Math.ceil(across / head) } : { kind: 'blocked' };
  if (along <= length) {
    if (across <= head) return { kind: 'fits' };
    if (across <= widest) return { kind: 'margins', marginPx: (across - head) / 2 };
  }
  return { kind: 'shrinks', scale: Math.min(1, head / across, length / along), fitsTurned: along <= widest && across <= length, canSplit };
}

/** Suggest the sizes that use at least half of the print head, for the paper it takes. */
export function suitsPrinter(preset: Preset, printer: Printer, paperKey?: string | null): boolean {
  if (preset.media_type !== 'any' && preset.media_type !== printer.media_type) return false;
  const widest = widestLabelPx(printer, paperKey);
  const width = preset.width_mm * printer.dpi / 25.4, height = preset.height_mm * printer.dpi / 25.4;
  const [across, along] = isTurned(preset.is_rotated, printer, paperKey) ? [height, width] : [width, height];
  return Math.round(across) <= widest && across >= widest / 2
    && Math.round(along) <= (printLengthPx(printer, paperKey) ?? Infinity);
}
