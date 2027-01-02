import { resolveDpi } from '../../domain/document';
import { scaleItem } from '../../domain/geometry';
import { rebuildTemplates, recalcAutoFit } from '../../domain/normalization';
import { apiJson } from '../../utils/apiClient';
import {
  asModel, changedPrinterSettings, isDiscoveredPrinter, isPrinterProfile, isPrinterScanResponse,
  isPrinterSupportedModelsResponse, modelKey, shownDarkness
} from '../../domain/printer';
import { errorMessage } from '../errors';

const EMPTY_PROFILE = { speed: 0, energy: 0, feed_lines: 50, paper_mode: null };

const OFFLINE_CHOICE = 'catlabel_selected_offline_profile_v1';
const LAST_PRINTER = 'catlabel_last_printer_v1';

let printerProfileRequestId = 0;
let runningSave = null;
let runningModelLoad = null;
// The server described the devices of a running scan before it knew of these choices.
let chosenDuringScan = new Map();

/** Keep only the latest choice: an offline profile by its address, a real printer with its facts. */
const rememberChoice = (address, info) => {
  const isOffline = info?.transport === 'offline';
  if (address && isOffline) localStorage.setItem(OFFLINE_CHOICE, address);
  else localStorage.removeItem(OFFLINE_CHOICE);
  if (address && info && !isOffline) localStorage.setItem(LAST_PRINTER, JSON.stringify(info));
  else localStorage.removeItem(LAST_PRINTER);
};

const readLastPrinter = () => {
  try {
    const printer = JSON.parse(localStorage.getItem(LAST_PRINTER));
    return isDiscoveredPrinter(printer) ? printer : null;
  } catch { return null; }
};

export const createPrinterSlice = (set, get) => ({
  selectedPrinter: null,
  selectedPrinterInfo: null,
  manualPrinters: (() => {
    if (typeof window === 'undefined') return [];
    try {
      const saved = JSON.parse(window.localStorage.getItem('catlabel_manual_printers') || '[]');
      return Array.isArray(saved)
        ? saved.filter((printer) => printer && typeof printer === 'object' && typeof printer.address === 'string').slice(0, 100)
        : [];
    } catch (e) {
      console.error('Failed to load manual printers', e);
      return [];
    }
  })(),
  addManualPrinter: (printer) => set((state) => {
    const newManual = [...state.manualPrinters.filter((p) => p.address !== printer.address), printer];
    if (typeof window !== 'undefined') {
      try { window.localStorage.setItem('catlabel_manual_printers', JSON.stringify(newManual)); }
      catch { return { manualPrinters: newManual, apiError: 'Offline profiles are available for this session, but browser storage could not retain them.' }; }
    }
    return { manualPrinters: newManual };
  }),
  removeManualPrinter: (address) => set((state) => {
    const newManual = state.manualPrinters.filter((p) => p.address !== address);
    if (typeof window !== 'undefined') {
      try { window.localStorage.setItem('catlabel_manual_printers', JSON.stringify(newManual)); }
      catch { return { manualPrinters: newManual, apiError: 'Offline profiles are available for this session, but browser storage could not retain them.' }; }
    }
    return { manualPrinters: newManual };
  }),
  printerModels: { status: 'idle', models: [] },
  /** Resolve to every model that CatLabel can print on, or null if the list cannot be loaded. */
  loadPrinterModels: () => {
    if (get().printerModels.status === 'ready') return Promise.resolve(get().printerModels.models);
    runningModelLoad ??= (async () => {
      set({ printerModels: { status: 'loading', models: [] } });
      try {
        const { models } = await apiJson('/api/printers/supported_models', {}, {
          validate: isPrinterSupportedModelsResponse, validationMessage: 'The list of printer models is malformed.'
        });
        set({ printerModels: { status: 'ready', models } });
        return models;
      } catch (error) {
        set({ printerModels: { status: 'failed', models: [], error: errorMessage(error, 'The list of printer models could not be loaded.') } });
        return null;
      } finally {
        runningModelLoad = null;
      }
    })();
    return runningModelLoad;
  },
  printerScan: { status: 'idle', devices: [], unrecognized: [], failures: [] },
  scanPrinters: async () => {
    if (get().printerScan.status === 'scanning') return;
    chosenDuringScan = new Map();
    set(state => ({ printerScan: { ...state.printerScan, status: 'scanning', failures: [] } }));
    try {
      const { devices, unrecognized, failures } = await apiJson('/api/printers/scan', {}, {
        validate: isPrinterScanResponse, validationMessage: 'Printer scan data is malformed.'
      });
      const isOld = ({ address }) => !chosenDuringScan.has(address);
      set({ printerScan: {
        status: 'done',
        devices: [...devices.filter(isOld), ...chosenDuringScan.values()],
        unrecognized: unrecognized.filter(isOld),
        failures
      } });
    } catch (error) {
      set(state => ({ printerScan: { ...state.printerScan, status: 'failed', failures: [errorMessage(error, 'The Bluetooth scan failed.')] } }));
    }
  },
  /** Store which model a device is, and select it. Reject if that cannot be stored. */
  choosePrinterModel: async (device, model) => {
    const isSelected = () => get().selectedPrinter === device.address;
    // Edits belong to the old model, and the server drops its settings with the change.
    if (isSelected() && await get().savePrinterProfile() === false && modelKey(get().selectedPrinterInfo) === modelKey(model)) {
      throw new Error(get().printerProfileSave.error);
    }
    await apiJson(`/api/printers/${device.address}/profile`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ chosen_model: modelKey(model) })
    }, { validate: isPrinterProfile });
    const printer = asModel(device, model);
    chosenDuringScan.set(printer.address, printer);
    set(state => ({
      ...(isSelected() ? { savedPrinterProfile: null } : {}),
      printerScan: {
        ...state.printerScan,
        devices: [...state.printerScan.devices.filter(({ address }) => address !== printer.address), printer],
        unrecognized: state.printerScan.unrecognized.filter(({ address }) => address !== printer.address)
      }
    }));
    await get().setSelectedPrinter(printer.address, printer);
  },
  /** Select what was used last. What a newer version knows better about its model comes first. */
  restorePrinterChoice: async () => {
    const last = readLastPrinter();
    if (get().selectedPrinter || (!last && get().manualPrinters.length === 0)) return;
    const models = await get().loadPrinterModels();
    if (models) {
      const current = new Map(models.map(model => [`manual-${model.model_id}`, model]));
      const refresh = printer => {
        const model = current.get(printer?.address);
        return model ? { ...printer, ...model, name: `Offline: ${model.name}` } : printer;
      };
      set(state => ({ manualPrinters: state.manualPrinters.map(refresh), selectedPrinterInfo: refresh(state.selectedPrinterInfo) }));
    }
    try {
      const address = localStorage.getItem(OFFLINE_CHOICE);
      const find = key => models?.find(item => modelKey(item) === key);
      // Somebody may have chosen another model for it since, here or through an agent.
      const profile = last && await apiJson(`/api/printers/${last.address}/profile`, {}, { validate: isPrinterProfile }).catch(() => null);
      const chosen = find(profile?.chosen_model);
      const model = last && find(modelKey(last));
      const printer = chosen ? asModel(last, chosen) : last
        ? (model || !models) && { ...last, ...model, name: last.name }
        : get().manualPrinters.find(item => item.address === address && item.transport === 'offline');
      if (printer && !get().selectedPrinter) await get().setSelectedPrinter(printer.address, printer);
    } catch (error) { set({ apiError: errorMessage(error, 'The last printer could not be restored.') }); }
  },
  printerProfile: EMPTY_PROFILE,
  // What the selected printer has stored, as the panel shows it. Null until it has loaded.
  savedPrinterProfile: null,
  printerProfileSave: { status: 'idle' },
  updatePrinterProfile: (changes) => {
    set((state) => ({ printerProfile: { ...state.printerProfile, ...changes } }));
    get().savePrinterProfile();
  },
  /** Resolve to whether everything is stored. Return null when there is nothing to store. */
  savePrinterProfile: () => {
    const findUnsaved = () => {
      const { selectedPrinter: printer, selectedPrinterInfo, printerProfile: edited, savedPrinterProfile: saved } = get();
      if (!printer || !saved) return null;
      const changes = changedPrinterSettings(saved, edited, selectedPrinterInfo?.capabilities);
      return Object.keys(changes).length > 0 ? { printer, edited, changes } : null;
    };
    if (!runningSave && !findUnsaved()) return null;
    runningSave ??= (async () => {
      let unsaved;
      try {
        // Edits made during a request go out together in the next one.
        while ((unsaved = findUnsaved())) {
          set({ printerProfileSave: { status: 'saving' } });
          await apiJson(`/api/printers/${unsaved.printer}/profile`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(unsaved.changes)
          }, { validate: isPrinterProfile });
          set({ savedPrinterProfile: unsaved.edited });
        }
        set({ printerProfileSave: { status: 'saved' } });
        return true;
      } catch (error) {
        // The server may have stored them before the answer was lost, so send them
        // again next time, even if they were changed back.
        const uncertain = Object.fromEntries(Object.keys(unsaved.changes).map(name => [name, undefined]));
        set({ savedPrinterProfile: { ...get().savedPrinterProfile, ...uncertain }, printerProfileSave: { status: 'failed', error: errorMessage(error, 'The printer settings could not be saved.') } });
        return false;
      } finally {
        runningSave = null;
      }
    })();
    return runningSave;
  },
  setSelectedPrinter: async (mac, info) => {
    const requestId = ++printerProfileRequestId;
    const saving = get().savePrinterProfile();
    if (saving) {
      // Settings belong to one printer, so store them before another takes its place.
      const isSaved = await saving;
      if (requestId !== printerProfileRequestId) return;
      if (!isSaved) set({ apiError: 'The last changes to the previous printer\'s settings could not be saved.' });
    }
    try { rememberChoice(mac, info); }
    catch { set({ apiError: 'This printer choice could not be remembered in browser storage.' }); }
    const currentState = get();
    let newW = currentState.canvasWidth;
    let newH = currentState.canvasHeight;
    let nextItems = currentState.items;
    let rot = currentState.isRotated;
    let border = currentState.canvasBorder;

    const hasDocument = currentState.currentProjectId != null || currentState.items.length > 0
      || currentState.pageLayouts.some((layout) => layout.htmlContent || layout.activeTemplate);
    // An empty design that merely takes the printer's size has nothing to save or undo.
    const isUntouched = !hasDocument && !currentState.isDocumentDirty
      && !currentState.canUndo && !currentState.canRedo;

    // Use the exact DPI passed by the hardware info payload
    const activeDpi = info ? resolveDpi(info.dpi) : resolveDpi(currentState.currentDpi);
    const calcMmToPx = (mm) => Math.round(mm * (activeDpi / 25.4));

    if (info) {
      const previous = currentState.selectedPrinterInfo;
      const isNewPrinter = previous?.address !== mac || previous?.model_id !== info.model_id;
      const isPreCutMedia = info.media_type === 'pre-cut';
      const previousDpi = currentState.currentDpi || currentState.settings?.default_dpi || 203;
      const dpiScale = activeDpi / previousDpi;

      if (Math.abs(dpiScale - 1) > 0.001) {
        newW = Math.max(1, Math.round(currentState.canvasWidth * dpiScale));
        newH = Math.max(1, Math.round(currentState.canvasHeight * dpiScale));
        nextItems = currentState.items.map((item) => scaleItem(item, dpiScale));
      }

      if (isNewPrinter && !hasDocument) {
        const label = info.default_label;
        const hardwareWidth = info.width_px || calcMmToPx(48);
        const fits = (currentState.isRotated ? newH : newW) <= hardwareWidth;

        if (label && (isPreCutMedia || !fits)) {
          newW = calcMmToPx(label.width_mm);
          newH = calcMmToPx(label.height_mm);
          rot = label.is_rotated;
          border = 'none';
        } else if (isPreCutMedia) {
          newW = hardwareWidth;
          newH = hardwareWidth;
          rot = false;
          border = 'none';
        } else if (!fits && hardwareWidth < 384) {
          newW = calcMmToPx(40);
          newH = hardwareWidth;
          rot = true;
          border = 'none';
        } else if (!fits) {
          newW = hardwareWidth;
          newH = hardwareWidth === 384 ? hardwareWidth : Math.round(hardwareWidth * 1.5);
          rot = false;
        }
      }
    }

    set({
      selectedPrinter: mac,
      selectedPrinterInfo: info,
      // Never show one printer's settings while another printer's are loading.
      printerProfile: EMPTY_PROFILE,
      savedPrinterProfile: null,
      printerProfileSave: { status: 'idle' },
      currentDpi: activeDpi,
      canvasWidth: newW,
      canvasHeight: newH,
      isRotated: rot,
      canvasBorder: border,
      items: recalcAutoFit(nextItems, currentState.batchRecords),
      pageLayouts: rebuildTemplates(currentState.pageLayouts, newW, newH)
    }, false, isUntouched ? { history: 'reset', document: 'replace' } : {});

    if (!mac) return;

    try {
      const profile = await apiJson(`/api/printers/${mac}/profile`, {}, { validate: isPrinterProfile });
      if (requestId !== printerProfileRequestId || get().selectedPrinter !== mac) return;
      const caps = info?.capabilities || {};
      const clamp = (value, min, max) => Math.min(Math.max(value, min), max);

      const normalizedEnergy = caps.density?.available
        ? shownDarkness(profile?.energy, caps.density)
        : (caps.energy?.available
            ? clamp(
                (profile?.energy > 0 ? profile.energy : caps.energy.default) || 5000,
                caps.energy.min || 1,
                caps.energy.max || 65535
              )
            : 0);

      const normalizedSpeed = caps.speed?.available
        ? clamp(
            profile?.speed > 0 ? profile.speed : (caps.speed.default || 0),
            caps.speed.min || 0,
            caps.speed.max || 100
          )
        : 0;

      const normalizedFeed = caps.feed?.available
        ? Math.max(0, profile?.feed_lines ?? (caps.feed.default ?? 50))
        : 0;
      const supportedPaperModes = Array.isArray(info?.supported_paper_modes) ? info.supported_paper_modes : [];
      const supportedPaperValues = supportedPaperModes.map((mode) => mode.value).filter(Boolean);
      const normalizedPaperMode = supportedPaperValues.length > 0
        ? (supportedPaperValues.includes(profile?.paper_mode) ? profile.paper_mode : supportedPaperValues[0])
        : null;
      const papers = info?.papers || [];
      const paper = papers.find(({ key }) => key === profile?.paper_preset)
        || papers.find(({ paper_mode }) => paper_mode === normalizedPaperMode);

      if (requestId !== printerProfileRequestId || get().selectedPrinter !== mac) return;
      const shown = {
        speed: normalizedSpeed,
        energy: normalizedEnergy,
        feed_lines: normalizedFeed,
        paper_mode: normalizedPaperMode,
        paper_preset: paper?.key ?? null
      };
      set({ printerProfile: shown, savedPrinterProfile: shown });
    } catch (e) {
      console.error("Failed to fetch printer profile", e);
      if (requestId === printerProfileRequestId && get().selectedPrinter === mac) {
        set({ apiError: errorMessage(e, 'Failed to load the printer profile.') });
      }
    }
  }
});
