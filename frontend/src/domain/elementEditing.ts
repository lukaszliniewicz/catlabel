import type { CanvasItem } from './document';
import { localBox } from './geometry';

interface FieldChange { name: string; value: unknown; type: string; checked?: boolean }
interface GeometryPatch { x: number; width: number; height?: number; align: 'center' }
const finite = (value: unknown, fallback: number): number => {
  if (typeof value !== 'number' && typeof value !== 'string') return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
};

export function fitElementWidth(item: CanvasItem, width: number): GeometryPatch {
  const box = localBox(item);
  const height = item.type === 'qrcode' ? width
    : item.type === 'image' ? Math.round(width * box.height / box.width)
      : Number(item.height) || undefined;
  return { x: 0, width, height, align: 'center' };
}

export function buildElementChange(item: CanvasItem, field: FieldChange): Record<string, string | number | boolean> | null {
  let value: string | number | boolean;
  if (field.type === 'checkbox') value = Boolean(field.checked);
  else if (field.type === 'number') {
    if ((typeof field.value !== 'number' && typeof field.value !== 'string') || String(field.value).trim() === '') return null;
    value = finite(field.value, NaN);
    if (!Number.isFinite(value)) return null;
    if (['width', 'height', 'size'].includes(field.name) && value <= 0) return null;
  } else {
    if (typeof field.value !== 'string') return null;
    value = field.value;
  }
  if (item.type === 'qrcode' && (field.name === 'width' || field.name === 'height') && typeof value === 'number') return { width: value, height: value };
  if (item.type === 'image' && (field.name === 'width' || field.name === 'height') && typeof value === 'number') {
    const oldWidth = finite(item.width, 0), oldHeight = finite(item.height, 0);
    if (oldWidth > 0 && oldHeight > 0) return field.name === 'width'
      ? { width: value, height: Math.max(1, Math.round(value * oldHeight / oldWidth)) }
      : { height: value, width: Math.max(1, Math.round(value * oldWidth / oldHeight)) };
  }
  return { [field.name]: value };
}

/** What a barcode says. EAN-13 bars end with a check digit that may not have been typed. */
export function barcodeText({ data, barcode_type }: { data?: unknown; barcode_type?: string }): string {
  const text = typeof data === 'string' ? data : '';
  if (barcode_type !== 'ean13' || !/^\d{12}$/.test(text)) return text;
  const sum = Array.from(text, Number).reduce((total, digit, index) => total + digit * (index % 2 ? 3 : 1), 0);
  return `${text}${(10 - (sum % 10)) % 10}`;
}
