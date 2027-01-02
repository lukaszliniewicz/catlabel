import { barcodeText } from './elementEditing';
import { applyVars } from './variables';

/** What a text says for a row of data. The number below an EAN-13 gets its last digit once the row is known. */
export const textOf = (item, record) => {
  const text = applyVars(item.text, record);
  return item.type === 'text' && item.barcode_type ? barcodeText({ data: text, barcode_type: item.barcode_type }) : text;
};
