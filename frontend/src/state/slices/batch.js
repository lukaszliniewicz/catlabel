import { describePrintError } from '../../utils/apiErrors';
import { apiJson } from '../../utils/apiClient';
import { isPrintReceipt } from '../../domain/print';
import { isPreparedPrintReceipt } from '../../domain/preparedPrint';
import { serializeCanvasDocument } from '../../domain/document';
import { labelFit } from '../../domain/labelFit';
import { countLabels, pagesToPrint, printObstacle } from '../../domain/printRequest';
import { buildBatchMatrix, buildBatchSequence, getRenderPixelCount, MAX_BATCH_RECORDS, MAX_PRINT_COPIES, MAX_PRINT_JOBS, MAX_RENDER_PIXELS } from '../../utils/batchData';

let nextPrintJobId = 0;

export const createBatchSlice = (set, get) => ({
  getStageB64: async () => {
    if (typeof window !== 'undefined' && window.__getStageB64) {
      return await window.__getStageB64();
    }
    return null;
  },
  batchRecords: [{}],
  printCopies: 1,
  selectedPagesForPrint: [],
  isPreparingForPrint: false,
  pendingPrintJob: null,
  printPreparationProgress: null,
  reportPrintPreparation: (jobId, completed) => {
    const state = get();
    if (!state.isPreparingForPrint || state.pendingPrintJob?.id !== jobId || !state.printPreparationProgress) return;
    set({ printPreparationProgress: { ...state.printPreparationProgress,
      completed: Math.max(state.printPreparationProgress.completed, Math.min(completed, state.printPreparationProgress.total)) } });
  },
  isPrinting: false,
  lastPrintReceipt: null,
  /** Why the last print did not work: a message, and if known some advice and details. */
  printProblem: null,
  clearPrintResult: () => set({ lastPrintReceipt: null, printProblem: null }),
  setIsPrinting: (val) => set({ isPrinting: val }),
  /** Print at once, or open the print panel if there is something to decide first. */
  requestPrint: async (pageIndices) => {
    const state = get();
    const shrinks = Boolean(state.selectedPrinterInfo?.width_px)
      && labelFit(state, state.selectedPrinterInfo, state.printerProfile?.paper_preset).kind === 'shrinks';
    if (!state.isPrintPanelOpen && (printObstacle(state) || shrinks)) {
      // The panel prints the ticked labels, so tick the ones that were asked for.
      if (pageIndices.join() !== pagesToPrint(state).join()) set({ selectedPagesForPrint: pageIndices });
      state.setPrintPanelOpen(true);
    } else await state.printPages(pageIndices);
  },
  cancelPrintPreparation: () => {
    if (get().isPreparingForPrint) set({ isPreparingForPrint: false, printPreparationProgress: null, pendingPrintJob: null });
  },
  togglePageForPrint: (pageIndex) => set((state) => {
    const current = state.selectedPagesForPrint;
    if (current.includes(pageIndex)) {
      return { selectedPagesForPrint: current.filter((p) => p !== pageIndex) };
    }
    return { selectedPagesForPrint: [...current, pageIndex] };
  }),
  printPages: async (pageIndices) => {
    const refuse = message => set({ printProblem: { message }, lastPrintReceipt: null });
    const requestedPrinter = get().selectedPrinter;
    const saving = get().savePrinterProfile();
    if (saving && !(await saving)) {
      refuse('Nothing was printed, because the changed printer settings could not be saved.');
      return;
    }
    const state = get();
    if (state.selectedPrinter !== requestedPrinter) {
      refuse('Nothing was printed, because another printer was selected in the meantime. Print again to use it.');
      return;
    }

    if (state.isPreparingForPrint || state.isPrinting) {
      return;
    }

    const obstacle = printObstacle(state);
    if (obstacle) { refuse(obstacle); return; }

    const normalizedPageIndices = Array.from(
      new Set((pageIndices || []).map((pageIndex) => Math.max(0, Number(pageIndex) || 0)))
    ).sort((a, b) => a - b);
    if (normalizedPageIndices.length === 0) return;

    const printJobCount = countLabels(state, normalizedPageIndices);
    if (printJobCount > MAX_PRINT_JOBS) {
      refuse(`These are ${printJobCount.toLocaleString()} labels. CatLabel prints up to `
        + `${MAX_PRINT_JOBS.toLocaleString()} at a time, so tick fewer labels, or use fewer rows or copies.`);
      return;
    }
    const renderPixels = getRenderPixelCount({
      width: state.canvasWidth,
      height: state.canvasHeight,
      jobs: printJobCount
    });
    if (renderPixels > MAX_RENDER_PIXELS) {
      refuse('There is not enough memory to prepare so many labels of this size at a time. Tick fewer labels, or use fewer rows or copies.');
      return;
    }

    let itemsToPrint = state.items;
    let finalBatchRecords = state.batchRecords || [{}];
    let finalPageIndices = normalizedPageIndices;

    itemsToPrint = state.items.filter((item) =>
      normalizedPageIndices.includes(Number(item.pageIndex ?? 0))
    );

    set({
      isPreparingForPrint: true,
      printPreparationProgress: { completed: 0, total: printJobCount / (state.printCopies || 1) },
      lastPrintReceipt: null,
      printProblem: null,
      pendingPrintJob: {
        id: ++nextPrintJobId,
        macAddress: state.selectedPrinter,
        printerName: state.selectedPrinterInfo?.name,
        splitMode: state.splitMode,
        pageIndices: finalPageIndices,
        copies: state.printCopies || 1,
        batchRecords: finalBatchRecords,
        dither: state.dither,
        canvasState: serializeCanvasDocument({ ...state, items: itemsToPrint })
      }
    });
  },
  onLocalRenderComplete: async (images, renderError = null, jobId) => {
    const state = get();
    const pendingPrintJob = state.pendingPrintJob;

    if (!pendingPrintJob || pendingPrintJob.id !== jobId || state.isPrinting || !state.isPreparingForPrint) return false;
    set({ isPreparingForPrint: false, printPreparationProgress: null });

    if (renderError) {
      set({ pendingPrintJob: null, printProblem: {
        message: 'The labels could not be prepared. Nothing was sent to the printer.', details: [String(renderError.message || renderError)]
      } });
      return;
    }

    const prepared = isPreparedPrintReceipt(images) ? images : null;
    if (prepared && prepared.next_index !== prepared.total) {
      set({ pendingPrintJob: null, printProblem: { message: 'Not all labels could be prepared. Nothing was sent to the printer.' } });
      return false;
    }
    if (!prepared && (!images || images.length === 0)) {
      set({ pendingPrintJob: null });
      return;
    }

    set({ isPrinting: true });

    try {
      // A committed print can outlast a browser deadline. Keep the submission
      // guard until the backend responds; its printer operations own timeouts.
      const receipt = await apiJson(prepared ? `/api/print/prepared/${prepared.prepared_id}/commit` : '/api/print/images', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mac_address: pendingPrintJob.macAddress,
          ...(prepared ? { copies: pendingPrintJob.copies, pages_per_record: pendingPrintJob.pageIndices.length } : { images }),
          split_mode: pendingPrintJob.splitMode,
          is_rotated: pendingPrintJob.canvasState.isRotated || false,
          dither: pendingPrintJob.dither
        })
      }, { timeoutMs: 0, fallback: 'Print failed', validate: isPrintReceipt,
        validationMessage: 'CatLabel does not know how the print went. Look at what came out before you print again.' });
      set({ lastPrintReceipt: { ...receipt, printerAddress: pendingPrintJob.macAddress, printerName: pendingPrintJob.printerName } });
    } catch (e) {
      console.error(e);
      set({ printProblem: await describePrintError(e) });
    } finally {
      set({ isPrinting: false, pendingPrintJob: null });
    }
  },
  setBatchRecords: (records) => {
    const validRecords = Array.isArray(records) && records.length ? records : [{}];
    set(validRecords.length > MAX_BATCH_RECORDS
      ? { batchGenerationError: `Batch data is limited to ${MAX_BATCH_RECORDS.toLocaleString()} records.` }
      : { batchRecords: validRecords, batchGenerationError: '' });
  },
  batchGenerationError: '',
  clearBatchGenerationError: () => set({ batchGenerationError: '' }),
  generateBatchMatrix: (matrixDef) => {
    try {
      get().setBatchRecords(buildBatchMatrix(matrixDef, get().batchRecords));
      return true;
    } catch (error) {
      set({ batchGenerationError: error.message });
      return false;
    }
  },
  generateBatchSequence: (seqDef) => {
    try {
      get().setBatchRecords(buildBatchSequence(seqDef, get().batchRecords));
      return true;
    } catch (error) {
      set({ batchGenerationError: error.message });
      return false;
    }
  },
  updateBatchRecord: (index, newRecord) => set((state) => {
    const newRecords = [...state.batchRecords];
    newRecords[index] = newRecord;
    return {
      batchRecords: newRecords
    };
  }),
  addBatchRecord: (record = {}) => set((state) => {
    if (state.batchRecords.length >= MAX_BATCH_RECORDS) {
      return {
        batchGenerationError: `Batch data is limited to ${MAX_BATCH_RECORDS.toLocaleString()} records.`
      };
    }
    const newRecords = [...state.batchRecords, record];
    return {
      batchRecords: newRecords,
      batchGenerationError: ''
    };
  }),
  removeBatchRecord: (index) => set((state) => {
    const newRecords = state.batchRecords.filter((_, i) => i !== index);
    const validRecords = newRecords.length ? newRecords : [{}];
    return {
      batchRecords: validRecords
    };
  }),
  setPrintCopies: (n) => set({
    printCopies: Math.min(MAX_PRINT_COPIES, Math.max(1, Number(n) || 1))
  })
});
