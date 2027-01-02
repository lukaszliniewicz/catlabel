import React, { useEffect, useState } from 'react';
import { applyVars } from '../../domain/variables';
import { codeProblem } from '../../rendering/codes';
import { useStore } from '../../store';

/** Say below the content of a code why it cannot be printed or may not scan. */
export default function CodeCheck({ item }) {
  const records = useStore(state => state.batchRecords);
  const [problem, setProblem] = useState('');
  const { type, data, barcode_type: format = 'code128', width, height } = item;
  useEffect(() => {
    let isCurrent = true;
    const check = async () => {
      const values = records.map(record => applyVars(String(data ?? ''), record));
      for (const value of new Set(values)) {
        const found = await codeProblem(type, value, format, width, height);
        if (!isCurrent) return;
        if (found) { setProblem(values.length > 1 ? `Row ${values.indexOf(value) + 1}: ${found}` : found); return; }
        // Leave time for typing between the rows of a large batch.
        if (values.length > 1) await new Promise(resolve => { setTimeout(resolve); });
      }
      setProblem('');
    };
    check().catch(() => {});
    return () => { isCurrent = false; };
  }, [records, type, data, format, width, height]);
  return problem && <p role="status" className="mt-1.5 text-xs leading-relaxed text-red-700 dark:text-red-300">{problem}</p>;
}
