import React from 'react';
import { useShallow } from 'zustand/react/shallow';
import { isTurned, labelFit, printLengthPx, printWidthPx } from '../domain/labelFit';
import { useStore } from '../store';

const actionClass = 'min-h-11 px-1 font-medium underline underline-offset-2';

/** Say beside the Print button what happens to a label that is wider than the print head. */
export default function LabelFitNotice({ onChooseSize }) {
  const { canvasWidth, canvasHeight, isRotated, splitMode, printer, paperKey, setCanvasGeometry, setSplitMode, getPxToMm } = useStore(useShallow(state => ({
    canvasWidth: state.canvasWidth, canvasHeight: state.canvasHeight, isRotated: state.isRotated, splitMode: state.splitMode,
    printer: state.selectedPrinterInfo, paperKey: state.printerProfile?.paper_preset,
    setCanvasGeometry: state.setCanvasGeometry, setSplitMode: state.setSplitMode, getPxToMm: state.getPxToMm
  })));
  if (!printer?.width_px) return null;
  const fit = labelFit({ canvasWidth, canvasHeight, isRotated, splitMode }, printer, paperKey);
  if (fit.kind === 'fits') return null;

  const mm = px => `${Number(Number(getPxToMm(px)).toFixed(1))} mm`;
  const sides = [mm(canvasWidth), mm(canvasHeight)];
  const [across, along] = isTurned(isRotated, printer, paperKey) ? sides.reverse() : sides;
  const head = mm(printWidthPx(printer, paperKey));
  const length = printLengthPx(printer, paperKey);
  if (fit.kind === 'margins' || fit.kind === 'strips') {
    return <p role="status" className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-300">
      {fit.kind === 'margins'
        ? `This printer prints ${head} of the ${across} label. The shaded edges stay blank.`
        : `Prints as ${fit.count} strips, each ${head} wide or less. The red lines show the joins.`}
    </p>;
  }
  const size = length
    ? `The label is ${across} by ${along}, but this paper takes ${head} by ${mm(length)}.`
    : `The label is ${across} across, but this printer prints ${head}.`;
  return <div role="status" className="border-l-2 border-amber-500 pl-3 text-xs leading-relaxed text-neutral-800 dark:text-neutral-200">
    <p>{size} {fit.kind === 'blocked'
      ? 'Labels of a fixed size cannot be printed in strips.'
      : `It will shrink to ${Math.max(1, Math.round(fit.scale * 100))}% of its size.`}</p>
    <div className="flex flex-wrap gap-x-3">
      {fit.kind === 'blocked' && <button type="button" className={actionClass} onClick={() => setSplitMode(false)}>Turn strips off</button>}
      {fit.fitsTurned && <button type="button" className={actionClass} onClick={() => setCanvasGeometry(canvasWidth, canvasHeight, !isRotated)}>Turn it to fit</button>}
      {fit.canSplit && <button type="button" className={actionClass} onClick={() => setSplitMode(true)}>Print in strips</button>}
      <button type="button" className={actionClass} onClick={onChooseSize}>Choose a size</button>
    </div>
  </div>;
}
