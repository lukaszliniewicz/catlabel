import { buildCanvasDocumentPatch, buildTemplateHtml, rebuildTemplates } from '../../domain/normalization';
import { cloneItem } from '../../domain/items';
import { barcodeText } from '../../domain/elementEditing';
import { MAX_PRINT_COPIES } from '../../utils/batchData';
import limits from '../../../../catlabel/data/resource_limits.json';
import { arrangeItems, boundsOf, centreItem, fitItems, itemBounds, outOfGroup, placeItem, scaleItem } from '../../domain/geometry';
import { getPageIndices, getPageItems, normalizePageIndex } from '../../utils/canvasPages';
import { newId } from '../../utils/newId';
import { restoreStep } from '../history';

/** As many copies as are printed at most, because thousands would freeze the editor. */
const copyCount = copies => Math.min(MAX_PRINT_COPIES, Math.max(1, Number(copies) || 1));

const presetPatch = (state, preset) => ({
  canvasWidth: state.getMmToPx(preset.width_mm ?? preset.w ?? 48),
  canvasHeight: state.getMmToPx(preset.height_mm ?? preset.h ?? 48),
  isRotated: preset.is_rotated ?? preset.rotated ?? false,
  splitMode: preset.split_mode ?? preset.splitMode ?? false,
  canvasBorder: preset.border || 'none',
  chosenPresetId: preset.id ?? null
});

/** Tell whether a label holds more than a template, which can be replaced without a loss. */
export const hasOwnContent = ({ items, pageLayouts }, pageIndex) => {
  const layout = pageLayouts.find(candidate => candidate.pageIndex === pageIndex);
  return getPageItems(items, pageIndex).length > 0 || Boolean(layout?.htmlContent && !layout.activeTemplate);
};

export const createDocumentSlice = (set, get) => ({
  history: [],
  historyIndex: -1,
  canUndo: false,
  canRedo: false,
  undo: () => set((state) => {
    if (state.historyIndex > 0) {
      const newIndex = state.historyIndex - 1;
      return {
        ...restoreStep(state.history[newIndex], state),
        historyIndex: newIndex,
        selectedId: null,
        selectedIds: [],
        canUndo: newIndex > 0,
        canRedo: true
      };
    }
    return state;
  }, false, { history: 'travel' }),
  redo: () => set((state) => {
    if (state.history && state.historyIndex < state.history.length - 1) {
      const newIndex = state.historyIndex + 1;
      return {
        ...restoreStep(state.history[newIndex], state),
        historyIndex: newIndex,
        selectedId: null,
        selectedIds: [],
        canUndo: true,
        canRedo: newIndex < state.history.length - 1
      };
    }
    return state;
  }, false, { history: 'travel' }),
  items: [],
  canvasWidth: 384,
  canvasHeight: 384,
  canvasBorder: 'none',
  canvasBorderThickness: 4,
  splitMode: false,
  isRotated: false,
  pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: null }],
  setHtmlContent: (val) => set((state) => {
    const layouts = [...state.pageLayouts];
    const idx = layouts.findIndex(l => l.pageIndex === state.currentPage);
    if (idx >= 0) layouts[idx] = { ...layouts[idx], htmlContent: val, activeTemplate: null };
    else layouts.push({ pageIndex: state.currentPage, htmlContent: val, activeTemplate: null });
    return { pageLayouts: layouts };
  }),
  updateTemplateParams: (newParams) => set((state) => {
    const layout = state.pageLayouts.find(l => l.pageIndex === state.currentPage);
    if (!layout || !layout.activeTemplate) return state;
    const params = { ...layout.activeTemplate.params, ...newParams };

    const layouts = [...state.pageLayouts];
    const idx = layouts.findIndex(l => l.pageIndex === state.currentPage);
    layouts[idx] = {
      ...layout,
      activeTemplate: { ...layout.activeTemplate, params },
      htmlContent: buildTemplateHtml(layout.activeTemplate.id, params, state.canvasWidth, state.canvasHeight)
    };
    return { pageLayouts: layouts };
  }),
  ejectTemplate: () => set((state) => {
    const layouts = [...state.pageLayouts];
    const idx = layouts.findIndex(l => l.pageIndex === state.currentPage);
    if (idx >= 0) layouts[idx] = { ...layouts[idx], activeTemplate: null };
    return { pageLayouts: layouts };
  }),
  currentDpi: 203,
  currentPage: 0,
  /** Show a page. Elements stay selected if it is the page already in view. */
  setCurrentPage: (idx) => set((state) => {
    const currentPage = Math.max(0, Number(idx) || 0);
    return currentPage === state.currentPage ? state : { currentPage, selectedId: null, selectedIds: [] };
  }),
  addPage: () => set((state) => {
    const maxPage = Math.max(
      state.currentPage,
      ...state.items.map((item) => Number(item.pageIndex ?? 0)),
      ...state.pageLayouts.map((l) => Number(l.pageIndex ?? 0))
    );
    return {
      currentPage: maxPage + 1,
      pageLayouts: [...state.pageLayouts, { pageIndex: maxPage + 1, htmlContent: '', activeTemplate: null }],
      selectedId: null,
      selectedIds: []
    };
  }),
  deletePage: (pageIndex) => set((state) => {
    const targetPage = Math.max(0, Number(pageIndex) || 0);

    const newItems = state.items
      .filter((item) => Number(item.pageIndex ?? 0) !== targetPage)
      .map((item) => {
        const itemPage = Number(item.pageIndex ?? 0);
        return itemPage > targetPage ? { ...item, pageIndex: itemPage - 1 } : item;
      });

    const newLayouts = state.pageLayouts
      .filter(l => l.pageIndex !== targetPage)
      .map(l => l.pageIndex > targetPage ? { ...l, pageIndex: l.pageIndex - 1 } : l);

    if (newLayouts.length === 0) newLayouts.push({ pageIndex: 0, htmlContent: '', activeTemplate: null });

    const adjustedCurrentPage = state.currentPage > targetPage
      ? state.currentPage - 1
      : state.currentPage === targetPage
        ? Math.max(0, targetPage - 1)
        : state.currentPage;

    const newSelectedPages = state.selectedPagesForPrint
      .filter((p) => p !== targetPage)
      .map((p) => (p > targetPage ? p - 1 : p));

    return {
      items: newItems,
      pageLayouts: newLayouts,
      currentPage: adjustedCurrentPage,
      selectedId: null,
      selectedIds: [],
      selectedPagesForPrint: newSelectedPages
    };
  }),
  duplicatePage: (pageIndex) => set((state) => {
    const targetPage = Math.max(0, Number(pageIndex) || 0);

    const itemsToClone = state.items.filter((item) => Number(item.pageIndex ?? 0) === targetPage);
    const layoutToClone = state.pageLayouts.find(l => l.pageIndex === targetPage) || { htmlContent: '' };

    const maxPage = Math.max(
      state.currentPage,
      ...state.items.map((item) => Number(item.pageIndex ?? 0)),
      ...state.pageLayouts.map((l) => Number(l.pageIndex ?? 0))
    );
    const newPageIdx = maxPage + 1;

    const clones = itemsToClone.map((item) => cloneItem(item, { pageIndex: newPageIdx }));

    return {
      items: [...state.items, ...clones],
      pageLayouts: [...state.pageLayouts, { ...layoutToClone, pageIndex: newPageIdx }],
      currentPage: newPageIdx,
      selectedId: null,
      selectedIds: []
    };
  }),
  getPxToMm: (px) => {
    const dpi = get().currentDpi || get().settings?.default_dpi || 203;
    return (Number(px || 0) / (dpi / 25.4)).toFixed(1);
  },
  getMmToPx: (mm) => {
    const dpi = get().currentDpi || get().settings?.default_dpi || 203;
    return Math.round(Number(mm || 0) * (dpi / 25.4));
  },
  pxToMm: (px) => parseFloat(get().getPxToMm(px)),
  mmToPx: (mm) => get().getMmToPx(mm),
  chosenPresetId: null,
  getActivePreset: () => {
    const state = get();
    const { labelPresets, canvasWidth, canvasHeight, isRotated, getMmToPx, selectedPrinterInfo } = state;
    const vendor = (selectedPrinterInfo?.vendor || '').toLowerCase();

    const matches = labelPresets.filter((p) => {
      const presetWidthPx = getMmToPx(p.width_mm);
      const presetHeightPx = getMmToPx(p.height_mm);
      return p.is_rotated === isRotated
        && Math.abs(presetWidthPx - canvasWidth) <= 2 && Math.abs(presetHeightPx - canvasHeight) <= 2;
    });

    if (matches.length === 0) return null;
    // Several presets may have the same size. Name the one that was chosen.
    const chosen = matches.find(({ id }) => id === state.chosenPresetId);
    if (chosen) return chosen;

    if (vendor) {
      const vendorMatch = matches.find((p) => p.name.toLowerCase().includes(vendor));
      if (vendorMatch) return vendorMatch;
    }

    return matches[0];
  },
  hydrateCanvasState: (canvasState, options = {}) => set(
    (state) => ({
      ...buildCanvasDocumentPatch(canvasState, state),
      ...(options.resetHistory ? { zoomScale: null } : {}),
      ...(options.currentProjectId !== undefined
        ? { currentProjectId: options.currentProjectId }
        : {}),
      ...(options.currentProjectRevision !== undefined
        ? { currentProjectRevision: options.currentProjectRevision }
        : {})
    }),
    false,
    { history: options.resetHistory ? 'reset' : 'record',
      document: options.resetHistory ? 'replace' : undefined, dirty: options.dirty }
  ),
  applyPreset: (preset) => set((state) => {
    const size = presetPatch(state, preset);
    return { ...size, pageLayouts: rebuildTemplates(state.pageLayouts, size.canvasWidth, size.canvasHeight) };
  }),
  /**
   * Put a template on the label in view, or on a new label if this one has elements of its own.
   * `row` holds values for the batch data, which keeps its own where it has them.
   */
  createFromTemplate: (id, params, { preset = null, row = null } = {}) => set((state) => {
    const size = preset ? presetPatch(state, preset) : {};
    const { canvasWidth, canvasHeight } = { ...state, ...size };
    const pageIndex = hasOwnContent(state, state.currentPage) ? getPageIndices(state).at(-1) + 1 : state.currentPage;
    const others = state.pageLayouts.filter(layout => layout.pageIndex !== pageIndex);
    return {
      ...size,
      ...(row ? { batchRecords: state.batchRecords.map(record => ({ ...row, ...record })) } : {}),
      currentPage: pageIndex,
      selectedId: null,
      selectedIds: [],
      pageLayouts: [...rebuildTemplates(others, canvasWidth, canvasHeight), {
        pageIndex, activeTemplate: { id, params }, htmlContent: buildTemplateHtml(id, params, canvasWidth, canvasHeight)
      }]
    };
  }),
  setIsRotated: (val) => {
    const state = get();
    const nextRotation = Boolean(val);
    if (nextRotation === state.isRotated) return;
    state.setCanvasGeometry(state.canvasHeight, state.canvasWidth, nextRotation);
  },
  setCanvasBorder: (val) => set({ canvasBorder: val }),
  setCanvasBorderThickness: (val) => set({ canvasBorderThickness: val }),
  setSplitMode: (val) => set({ splitMode: val }),
  setItems: (items) => set({
    items,
    selectedId: null,
    selectedIds: [],
    selectedPagesForPrint: []
  }),
  /** Start with an empty label of the same size. Undo brings the last design back. */
  startNewDesign: () => set({
    items: [],
    selectedId: null,
    selectedIds: [],
    currentPage: 0,
    selectedPagesForPrint: [],
    currentProjectId: null,
    currentProjectRevision: null,
    batchRecords: [{}],
    canvasBorder: 'none',
    pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: null }]
  // Edits that were not saved are still there for Undo, so opening a project asks about them.
  }, false, { document: get().isDocumentDirty ? 'detach' : 'replace' }),
  clearPage: (pageIndex) => set((state) => ({
    items: state.items.filter((item) => normalizePageIndex(item.pageIndex) !== pageIndex),
    pageLayouts: state.pageLayouts.map((layout) => layout.pageIndex === pageIndex ? { pageIndex, htmlContent: '', activeTemplate: null } : layout),
    selectedId: null,
    selectedIds: []
  })),
  addItem: (item) => set((state) => {
    const nextItem = item.pageIndex === undefined ? { ...item, pageIndex: state.currentPage } : item;
    return {
      items: [...state.items, nextItem],
      selectedId: nextItem.id,
      selectedIds: [nextItem.id],
      currentPage: normalizePageIndex(nextItem.pageIndex)
    };
  }),
  /** Print what a barcode says below its bars. Without room on the label, the bars become shorter. */
  addBarcodeText: (id) => set((state) => {
    const { items, canvasHeight, settings } = state;
    const code = items.find((item) => item.id === id);
    const height = Math.round(Math.min(code.height / 2, Math.max(20, code.height / 4)));
    const room = Math.max(0, canvasHeight - code.y - code.height);
    const bars = code.height - Math.max(0, height - room);
    const text = {
      id: newId(), type: 'text', text: barcodeText(code), pageIndex: code.pageIndex,
      ...(code.barcode_type === 'ean13' ? { barcode_type: 'ean13' } : {}),
      x: code.x, y: code.y + bars, width: code.width, height,
      size: height, weight: 400, font: settings.default_font, align: 'center', verticalAlign: 'middle', padding: 0, fit_to_width: true, no_wrap: true
    };
    return { items: [...items.map((item) => (item === code ? { ...code, height: bars } : item)), text], selectedId: text.id, selectedIds: [text.id] };
  }),
  /** Add a new element in the middle of the label and open its settings. */
  insertItem: (element) => {
    const { items, currentPage, canvasWidth, canvasHeight, addItem, showElementSettings } = get();
    addItem({ ...placeItem(element, canvasWidth, canvasHeight, getPageItems(items, currentPage)), id: newId() });
    showElementSettings({ isNew: true });
  },
  /** Add pictures, such as the pages of a PDF, each on a label of its own. The first one goes on the given label.
   * Say whether the label was too small for their real size. */
  addPictures: (pictures, pageIndex) => {
    const state = get();
    const pages = getPageIndices(state);
    if (pages.length + pictures.length - 1 > limits.max_print_jobs || state.items.length + pictures.length > limits.max_canvas_entries) {
      throw new Error(`A design can have up to ${limits.max_print_jobs} labels. Import fewer pages at a time.`);
    }
    const first = pages.includes(pageIndex) ? pageIndex : state.currentPage;
    // New labels follow the last one. Where the numbers end, they fill the gaps before it.
    const unused = Array.from({ length: limits.max_print_jobs }, (_, index) => index).filter((index) => !pages.includes(index));
    const following = unused.filter((index) => index > pages.at(-1));
    const added = following.length >= pictures.length - 1 ? following : unused;
    const { canvasWidth, canvasHeight } = state;
    let isReduced = false;
    const items = pictures.map(({ width, height, ...picture }, index) => {
      const fit = Math.min(canvasWidth / width, canvasHeight / height);
      // A page that is a dot too large stays as it is, because every change of size blurs its codes.
      const scale = fit < 0.99 ? fit : 1;
      isReduced ||= scale < 1;
      const item = { id: newId(), type: 'image', ...picture, width: width * scale, height: height * scale,
        pageIndex: index ? added[index - 1] : first };
      return { ...item, ...centreItem(item, canvasWidth, canvasHeight) };
    });
    set({
      items: [...state.items, ...items],
      pageLayouts: [...state.pageLayouts, ...items.slice(1).map((item) => ({ pageIndex: item.pageIndex, htmlContent: '', activeTemplate: null }))],
      currentPage: first, selectedId: items[0].id, selectedIds: [items[0].id]
    });
    return isReduced;
  },
  clipboard: { items: [], dpi: 203 },
  copySelected: () => set((state) => {
    const items = state.items.filter((item) => state.selectedIds.includes(item.id));
    return items.length ? { clipboard: { items, dpi: state.currentDpi } } : state;
  }),
  paste: () => {
    const { clipboard, currentDpi, insertCopies } = get();
    insertCopies(clipboard.items.map((item) => scaleItem(item, currentDpi / clipboard.dpi)));
  },
  duplicateSelected: () => {
    const { items, selectedIds, insertCopies } = get();
    insertCopies(items.filter((item) => selectedIds.includes(item.id)));
  },
  /** Add copies to the label in view and select them, moved aside if they would hide an element. */
  insertCopies: (originals) => set((state) => {
    if (!originals.length) return state;
    const onPage = getPageItems(state.items, state.currentPage);
    let shift = 0;
    while (onPage.some(({ x, y }) => x === originals[0].x + shift && y === originals[0].y + shift)) shift += 16;
    const copies = originals.map((item) => cloneItem(item, { x: item.x + shift, y: item.y + shift, pageIndex: state.currentPage }));
    return { items: [...state.items, ...copies], selectedIds: copies.map(({ id }) => id), selectedId: copies.at(-1).id };
  }),
  arrangeSelected: (how) => set((state) => {
    const arranged = arrangeItems(state.items.filter((item) => state.selectedIds.includes(item.id)), how);
    return { items: state.items.map((item) => arranged.find(({ id }) => id === item.id) ?? item) };
  }),
  /** Bring everything on a page inside the label and keep its arrangement. */
  fitPage: (pageIndex) => set((state) => {
    const fitted = fitItems(getPageItems(state.items, pageIndex), state.canvasWidth, state.canvasHeight);
    return { items: state.items.map((item) => fitted.find(({ id }) => id === item.id) ?? item) };
  }),
  duplicateItem: (id, copies, gapMm) => set((state) => {
    const itemToClone = state.items.find(i => i.id === id);
    if (!itemToClone) return state;

    const newItems = [];
    const gapPx = get().getMmToPx(gapMm);
    const { height } = itemBounds(itemToClone);

    let currentY = itemToClone.y;

    for (let i = 1; i <= copyCount(copies); i++) {
      currentY += height + gapPx;
      newItems.push(cloneItem(itemToClone, { y: currentY }));
    }
    return { items: [...state.items, ...newItems] };
  }),
  multiplyWorkspace: (copies) => set((state) => {
    const totalCopies = copyCount(copies);

    const currentItems = state.items.filter((item) => Number(item.pageIndex ?? 0) === state.currentPage);
    const currentLayout = state.pageLayouts.find(l => l.pageIndex === state.currentPage) || { htmlContent: '' };

    const maxPage = Math.max(
      state.currentPage,
      ...state.items.map((item) => Number(item.pageIndex ?? 0)),
      ...state.pageLayouts.map((l) => Number(l.pageIndex ?? 0))
    );
    const newItems = [...state.items];
    const newLayouts = [...state.pageLayouts];

    for (let i = 1; i <= totalCopies; i++) {
      const targetPage = maxPage + i;
      const clones = currentItems.map((item) => cloneItem(item, { pageIndex: targetPage }));
      newItems.push(...clones);
      newLayouts.push({ ...currentLayout, pageIndex: targetPage });
    }

    return {
      items: newItems,
      pageLayouts: newLayouts,
      selectedId: null
    };
  }),
  updateItem: (id, newAttrs) => set((state) => {
    if (!state.items.some(item => item.id === id)) return state;
    return { items: state.items.map((item) => item.id === id ? { ...item, ...newAttrs } : item) };
  }),
  moveItemZ: (dir) => set((state) => {
    if (!state.selectedId) return state;

    const items = [...state.items];
    const idx = items.findIndex((item) => item.id === state.selectedId);
    if (idx < 0) return state;

    const item = items[idx];
    const pageItems = items.filter((candidate) => candidate.pageIndex === item.pageIndex);
    const pageIdx = pageItems.findIndex((candidate) => candidate.id === item.id);

    if (dir === 'up' && pageIdx < pageItems.length - 1) {
      const targetId = pageItems[pageIdx + 1].id;
      const targetIdx = items.findIndex((candidate) => candidate.id === targetId);
      [items[idx], items[targetIdx]] = [items[targetIdx], items[idx]];
    } else if (dir === 'down' && pageIdx > 0) {
      const targetId = pageItems[pageIdx - 1].id;
      const targetIdx = items.findIndex((candidate) => candidate.id === targetId);
      [items[idx], items[targetIdx]] = [items[targetIdx], items[idx]];
    }

    return { items };
  }),
  groupSelected: () => set((state) => {
    if (state.selectedIds.length < 2) return state;

    const selectedItems = state.items.filter((item) => state.selectedIds.includes(item.id));
    if (selectedItems.length < 2) return state;

    const bounds = boundsOf(selectedItems);

    const children = selectedItems.map((item) => ({
      ...item,
      x: item.x - bounds.x,
      y: item.y - bounds.y
    }));

    const newGroup = {
      id: newId(),
      type: 'group',
      ...bounds,
      pageIndex: selectedItems[0].pageIndex,
      children
    };

    const newItems = state.items.filter((item) => !state.selectedIds.includes(item.id));
    newItems.push(newGroup);

    return {
      items: newItems,
      selectedIds: [newGroup.id],
      selectedId: newGroup.id
    };
  }),
  ungroupSelected: () => set((state) => {
    const group = state.items.find((item) => item.id === state.selectedId && item.type === 'group');
    if (!group) return state;

    const newItems = state.items.filter((item) => item.id !== group.id);
    const ungroupedIds = [];

    group.children.forEach((child) => {
      const id = newId();
      ungroupedIds.push(id);
      newItems.push({
        ...child,
        ...outOfGroup(child, group),
        id,
        pageIndex: group.pageIndex
      });
    });

    return {
      items: newItems,
      selectedIds: ungroupedIds,
      selectedId: ungroupedIds[0] || null
    };
  }),
  fitGroupToWidth: () => set((state) => {
    const group = state.items.find((item) => item.id === state.selectedId && item.type === 'group');
    if (!group || !group.width) return state;

    const newGroup = { ...scaleItem(group, state.canvasWidth / group.width), x: 0, y: group.y };
    return { items: state.items.map((item) => item.id === group.id ? newGroup : item) };
  }),
  deleteItem: (id) => set((state) => {
    const newItems = state.items.filter((item) => item.id !== id);
    const newIds = state.selectedIds.filter((itemId) => itemId !== id);
    return {
      items: newItems,
      selectedIds: newIds,
      selectedId: newIds.length > 0 ? newIds[newIds.length - 1] : null
    };
  }),
  deleteSelectedItems: () => set((state) => {
    const newItems = state.items.filter((item) => !state.selectedIds.includes(item.id));
    return {
      items: newItems,
      selectedIds: [],
      selectedId: null
    };
  }),
  moveSelectedItems: (dx, dy) => set((state) => {
    if (state.selectedIds.length === 0) return state;
    const newItems = state.items.map(item => {
      if (state.selectedIds.includes(item.id)) {
        return { ...item, x: item.x + dx, y: item.y + dy };
      }
      return item;
    });
    return { items: newItems };
  }),
  setCanvasGeometry: (width, height, isRotated = get().isRotated) => set((state) => {
    const nextWidth = Math.min(20_000, Math.max(1, Number(width) || 1));
    const nextHeight = Math.min(20_000, Math.max(1, Number(height) || 1));
    return {
      canvasWidth: nextWidth,
      canvasHeight: nextHeight,
      isRotated: Boolean(isRotated),
      pageLayouts: rebuildTemplates(state.pageLayouts, nextWidth, nextHeight)
    };
  }),
  setCanvasSize: (width, height) => get().setCanvasGeometry(width, height, get().isRotated)
});
