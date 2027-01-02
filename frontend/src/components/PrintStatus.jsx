import React from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../store';
import { describePrint } from '../domain/printRequest';
import { secondaryButton } from './styles';

/** Show how the print goes, stop it while that is possible, and say what went wrong. */
export default function PrintStatus() {
  const message = useStore(describePrint);
  const { isPreparing, progress, problem, cancelPrintPreparation } = useStore(useShallow(state => ({
    isPreparing: state.isPreparingForPrint, progress: state.printPreparationProgress, problem: state.printProblem,
    cancelPrintPreparation: state.cancelPrintPreparation
  })));
  if (!message && problem) {
    return <div role="alert" className="space-y-2 text-sm leading-relaxed text-red-900 dark:text-red-200">
      <p className="font-semibold">{problem.message}</p>
      {problem.advice && <p>{problem.advice}</p>}
      {problem.details?.length > 0 && <details>
        <summary className="cursor-pointer py-1">Details</summary>
        {problem.details.map(line => <p key={line} className="break-words text-xs">{line}</p>)}
      </details>}
    </div>;
  }
  if (!message) return null;
  return <div className="space-y-2 text-sm leading-relaxed">
    <p>{message}</p>
    {isPreparing && <>
      {progress && <progress aria-label="Labels prepared" max={progress.total} value={progress.completed} className="w-full accent-blue-700" />}
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-neutral-600 dark:text-neutral-400">Nothing has been sent to the printer yet.</p>
        <button type="button" onClick={cancelPrintPreparation} className={secondaryButton}>Cancel</button>
      </div>
    </>}
  </div>;
}
