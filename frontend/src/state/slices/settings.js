import { forgetMeasurements } from '../../rendering/textFit';
import { fontFaces } from '../../domain/fonts';
import { apiFetch, apiJson, isArrayPayload, isObjectPayload } from '../../utils/apiClient';
import { errorMessage } from '../errors';
import { scaleItem } from '../../domain/geometry';
import { buildTemplateHtml } from '../../domain/normalization';
import { readPreferences, storePreferences } from '../../utils/preferences';

// Text may get another size with other fonts, but nobody has edited the design.
const REMEASURED = { history: 'skip', document: 'remeasured' };

export const createSettingsSlice = (set, get) => ({
  ...readPreferences(),
  setDither: (dither) => { set({ dither }); storePreferences(get()); },
  fonts: [],
  labelPresets: [],
  addresses: [],
  settings: { paper_width_mm: 58.0, print_width_mm: 48.0, default_dpi: 203, speed: 0, energy: 0, feed_lines: 50, default_font: 'RobotoCondensed.ttf', intended_media_type: 'unknown' },
  settingsLoaded: false,
  settingsSaveStatus: 'idle',
  settingsSaveError: '',
  fetchPresets: async () => {
    try {
      let data = await apiJson('/api/presets', {}, {
        validate: isArrayPayload,
        validationMessage: 'Preset data is malformed.'
      });

      const standard48 = data.find((p) => p.name.includes('Standard Square (48x48mm)'));
      const a6Shipping = data.find((p) => p.name.includes('A6 Shipping'));

      data = data.filter((p) => p !== standard48 && p !== a6Shipping);

      if (standard48) data.unshift(standard48);
      if (a6Shipping) data.push(a6Shipping);

      set({ labelPresets: data });
    } catch (e) {
      console.error("Failed to fetch presets", e);
      set({ apiError: errorMessage(e, 'Failed to load presets.') });
    }
  },
  savePreset: async (presetData) => {
    const { name, description, media_type } = presetData;
    const state = get();
    const widthMm = parseFloat(state.getPxToMm(state.canvasWidth));
    const heightMm = parseFloat(state.getPxToMm(state.canvasHeight));

    try {
      await apiFetch('/api/presets', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          description: description || null,
          media_type: media_type || 'any',
          width_mm: widthMm,
          height_mm: heightMm,
          is_rotated: state.isRotated,
          split_mode: state.splitMode,
          border: state.canvasBorder
        })
      });
      await state.fetchPresets();
      return true;
    } catch (e) {
      console.error("Failed to save preset", e);
      set({ apiError: errorMessage(e, 'Failed to save the preset.') });
      return false;
    }
  },
  deletePreset: async (id) => {
    try {
      await apiFetch(`/api/presets/${id}`, { method: 'DELETE' });
      set(state => ({ labelPresets: state.labelPresets.filter(preset => preset.id !== id) }));
      await get().fetchPresets();
      return true;
    } catch (e) {
      console.error('Failed to delete preset', e);
      set({ apiError: errorMessage(e, 'Failed to delete the preset.') });
      return false;
    }
  },
  fetchAddresses: async () => {
    try {
      const data = await apiJson('/api/addresses', {}, {
        validate: isArrayPayload,
        validationMessage: 'Address data is malformed.'
      });
      set({ addresses: data });
    } catch (e) {
      console.error("Failed to fetch addresses", e);
      set({ apiError: errorMessage(e, 'Failed to load addresses.') });
    }
  },
  saveAddress: async (addr) => {
    try {
      await apiFetch('/api/addresses', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(addr)
      });
      get().fetchAddresses();
    } catch (e) {
      console.error("Failed to save address", e);
      set({ apiError: errorMessage(e, 'Failed to save the address.') });
    }
  },
  deleteAddress: async (id) => {
    try {
      await apiFetch(`/api/addresses/${id}`, { method: 'DELETE' });
      get().fetchAddresses();
    } catch (e) {
      console.error("Failed to delete address", e);
      set({ apiError: errorMessage(e, 'Failed to delete the address.') });
    }
  },
  fetchSettings: async () => {
    try {
      const data = await apiJson('/api/settings', {}, {
        validate: isObjectPayload,
        validationMessage: 'Settings data is malformed.'
      });
      set({ settings: data, settingsLoaded: true }, false, REMEASURED);
      return true;
    } catch (e) {
      console.error("Failed to fetch settings", e);
      set({ settingsLoaded: true, apiError: errorMessage(e, 'Failed to load settings.') });
      return false;
    }
  },
  fetchFonts: async () => {
    try {
      const data = await apiJson('/api/fonts', {}, {
        validate: isArrayPayload,
        validationMessage: 'Font data is malformed.'
      });
      set({ fonts: data });

      const oldStyle = document.getElementById('catlabel-uploaded-fonts');
      oldStyle?.remove();
      const style = document.createElement('style');
      style.id = 'catlabel-uploaded-fonts';
      style.textContent = fontFaces(data);
      document.head.appendChild(style);
      get().refreshFonts();
      return true;
    } catch (e) {
      console.error("Failed to fetch fonts", e);
      set({ apiError: errorMessage(e, 'Failed to load fonts.') });
      return false;
    }
  },
  fontsVersion: 0,
  /** Measure and draw text again with the fonts that have arrived. */
  refreshFonts: () => {
    forgetMeasurements();
    set((state) => ({ fontsVersion: state.fontsVersion + 1 }), false, REMEASURED);
  },
  /** Upload a font file and return its name, or nothing if that failed. */
  uploadFont: async (file) => {
    const formData = new FormData();
    formData.append("file", file);
    try {
      const font = await apiJson('/api/fonts', { method: 'POST', body: formData }, {
        validate: (data) => isObjectPayload(data) && typeof data.name === 'string',
        validationMessage: 'The uploaded font could not be confirmed.'
      });
      // Without the new list, the font is stored but cannot be shown yet.
      return await get().fetchFonts() ? font.name : undefined;
    } catch (e) {
      console.error("Failed to upload font", e);
      set({ apiError: errorMessage(e, 'Failed to upload the font file.') });
    }
  },
  setTheme: (theme) => { set({ theme }); storePreferences(get()); },
  setSettings: (settings) => set({ settings }),
  updateSettingsAPI: async (newSettings) => {
    const previous = get();
    if (previous.settingsSaveStatus === 'saving') return false;

    const rollback = {
      settings: previous.settings,
      currentDpi: previous.currentDpi,
      canvasWidth: previous.canvasWidth,
      canvasHeight: previous.canvasHeight,
      items: previous.items,
      pageLayouts: previous.pageLayouts
    };

    const requestedDpi = Number(newSettings?.default_dpi);
    const currentDpi = previous.currentDpi || previous.settings?.default_dpi || 203;
    const shouldScaleForDpi = !previous.selectedPrinter
      && Number.isFinite(requestedDpi)
      && requestedDpi > 0
      && Math.abs(requestedDpi - currentDpi) > 0.001;

    const options = shouldScaleForDpi ? {} : REMEASURED;
    let optimisticUpdate;
    if (shouldScaleForDpi) {
      const scale = requestedDpi / currentDpi;
      const nextWidth = Math.max(1, Math.round(previous.canvasWidth * scale));
      const nextHeight = Math.max(1, Math.round(previous.canvasHeight * scale));
      optimisticUpdate = {
        settings: newSettings,
        currentDpi: requestedDpi,
        canvasWidth: nextWidth,
        canvasHeight: nextHeight,
        items: previous.items.map((item) => scaleItem(item, scale)),
        pageLayouts: previous.pageLayouts.map((layout) => layout.activeTemplate ? {
          ...layout,
          htmlContent: buildTemplateHtml(layout.activeTemplate.id, layout.activeTemplate.params, nextWidth, nextHeight)
        } : layout)
      };
    } else {
      optimisticUpdate = { settings: newSettings };
    }

    set({ settingsSaveStatus: 'saving', settingsSaveError: '' }, false, { history: 'skip' });
    set(optimisticUpdate, false, options);
    const submittedDocument = get();
    const submittedSessionId = submittedDocument.documentSessionId;
    const submittedRevision = submittedDocument.documentRevision;

    try {
      await apiFetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newSettings)
      });
      set({ settingsSaveStatus: 'saved', settingsSaveError: '' }, false, { history: 'skip' });
      return true;
    } catch (e) {
      console.error("Failed to save settings", e);
      const message = errorMessage(e, 'Failed to save settings.');
      const current = get();
      const rollbackUpdate = {};

      if (current.settings === newSettings) {
        rollbackUpdate.settings = rollback.settings;
      }
      if (
        current.documentSessionId === submittedSessionId
        && current.documentRevision === submittedRevision
      ) {
        rollbackUpdate.currentDpi = rollback.currentDpi;
        rollbackUpdate.canvasWidth = rollback.canvasWidth;
        rollbackUpdate.canvasHeight = rollback.canvasHeight;
        rollbackUpdate.items = rollback.items;
        rollbackUpdate.pageLayouts = rollback.pageLayouts;
      }

      if (Object.keys(rollbackUpdate).length > 0) set(rollbackUpdate, false, options);
      set({
        settingsSaveStatus: 'failed',
        settingsSaveError: message,
        apiError: message
      }, false, { history: 'skip' });
      return false;
    }
  }
});
