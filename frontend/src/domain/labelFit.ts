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
  | { kind: 'shrinks'; scale: number; fitsTurned: boolean };

export const printWidthPx = (printer: Printer, paperKey?: string | null): number => (
  printer.papers?.find(paper => paper.key === paperKey)?.width_px ?? printer.width_px
);

const widestLabelPx = (printer: Printer, paperKey?: string | null): number => (
  Math.max(printWidthPx(printer, paperKey), printer.label_width_px ?? 0)
);

export function labelFit(canvas: Canvas, printer: Printer, paperKey?: string | null): LabelFit {
  const head = printWidthPx(printer, paperKey);
  const widest = widestLabelPx(printer, paperKey);
  const [across, along] = canvas.isRotated
    ? [canvas.canvasHeight, canvas.canvasWidth] : [canvas.canvasWidth, canvas.canvasHeight];
  if (across <= head) return { kind: 'fits' };
  if (across <= widest) return { kind: 'margins', marginPx: (across - head) / 2 };
  if (canvas.splitMode && printer.media_type !== 'pre-cut') return { kind: 'strips', count: Math.ceil(across / head) };
  return { kind: 'shrinks', scale: head / across, fitsTurned: along <= widest };
}

/** Suggest the sizes that use at least half of the print head, for the paper it takes. */
export function suitsPrinter(preset: Preset, printer: Printer, paperKey?: string | null): boolean {
  if (preset.media_type !== 'any' && preset.media_type !== printer.media_type) return false;
  const widest = widestLabelPx(printer, paperKey);
  const across = (preset.is_rotated ? preset.height_mm : preset.width_mm) * printer.dpi / 25.4;
  return Math.round(across) <= widest && across >= widest / 2;
}
