import { getPrintJobCount } from '../utils/batchData';
import { getPageIndices } from '../utils/canvasPages';

/** Say what keeps the chosen printer from printing, or nothing if it can. */
export const printObstacle = ({ selectedPrinter, selectedPrinterInfo }) => {
  if (!selectedPrinter) return 'Choose a printer first.';
  if (selectedPrinterInfo?.transport === 'offline') return 'This is a model to design for. Find the printer itself to print.';
  return null;
};

/** The labels that Print sends: the ticked ones, or all. */
export const pagesToPrint = state => {
  const pages = getPageIndices(state);
  const ticked = pages.filter(page => state.selectedPagesForPrint.includes(page));
  return ticked.length ? ticked : pages;
};

export const countLabels = (state, pages) => getPrintJobCount({
  records: state.batchRecords?.length || 1, copies: state.printCopies || 1, pages: pages.length
});

const labels = count => count === 1 ? '1 label' : `${count.toLocaleString()} labels`;

/** Describe the running or last print in a sentence, or return nothing. */
export const describePrint = state => {
  const { printPreparationProgress: progress, lastPrintReceipt: receipt } = state;
  if (state.isPreparingForPrint) {
    return progress?.total > 1 ? `Preparing label ${Math.min(progress.completed + 1, progress.total)} of ${progress.total}…` : 'Preparing the label…';
  }
  if (state.isPrinting) return `Printing on ${state.pendingPrintJob?.printerName || 'the printer'}. Keep it switched on and close by.`;
  if (!receipt) return '';
  return receipt.status === 'submitted'
    ? `${labels(receipt.submitted)} sent to ${receipt.printerName || 'the printer'}. CatLabel cannot see the paper, so check what came out.`
    : 'Nothing was printed.';
};
