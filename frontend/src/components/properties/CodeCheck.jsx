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
    // The longest row of a batch has the thinnest bars.
    const values = records.map(record => applyVars(String(data ?? ''), record));
    const longest = values.reduce((best, value) => value.length > best.length ? value : best, '');
    Promise.all([...new Set([values[0], longest])].map(value => codeProblem(type, value, format, width, height)))
      .then(problems => { if (isCurrent) setProblem(problems.find(Boolean) || ''); }, () => {});
    return () => { isCurrent = false; };
  }, [records, type, data, format, width, height]);
  return problem && <p role="status" className="mt-1.5 text-xs leading-relaxed text-red-700 dark:text-red-300">{problem}</p>;
}
