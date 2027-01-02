import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useStore } from '../../store';
import * as apiClient from '../../utils/apiClient';
import { applyAiCanvasResult } from '../../utils/aiCanvas';
const original = useStore.getState();
beforeEach(() => useStore.setState({ ...original, fetchProjects: vi.fn(), apiError: null }, true));
afterEach(() => { useStore.setState(original, true); vi.restoreAllMocks(); });
test('overwrite rejects a changed saved revision before sending any update', async () => {
  useStore.setState({ projects: [{ id: 8, revision: 4 }] });
  const request = vi.spyOn(apiClient, 'apiFetch');
  expect(await useStore.getState().updateProject(8, null, undefined, 3)).toBe(false);
  expect(request).not.toHaveBeenCalled();
  expect(useStore.getState().apiError).toContain('changed while confirmation');
});
test('recursive folder deletion detaches saved identity while retaining canvas and dirty recovery state', async () => {
  useStore.getState().hydrateCanvasState({ items: [{ id: 'kept', type: 'text' }] }, { currentProjectId: 8, currentProjectRevision: 4 });
  useStore.setState({ categories: [{ id: 1 }, { id: 3, parent_id: 2 }, { id: 2, parent_id: 1 }], projects: [{ id: 8, category_id: 3 }] });
  const request = vi.spyOn(apiClient, 'apiFetch').mockResolvedValue({});
  expect(await useStore.getState().deleteCategory(1)).toBe(true);
  expect(request).toHaveBeenCalledWith('/api/categories/1', { method: 'DELETE' });
  expect(useStore.getState()).toMatchObject({ currentProjectId: null, currentProjectRevision: null, items: [{ id: 'kept' }], isDocumentDirty: true });
});
test.each(['deleteProject', 'deleteCategory'])('%s failure retains identity and canvas and reports false', async method => {
  useStore.setState({ currentProjectId: 8, currentProjectRevision: 4, items: [{ id: 'kept' }] });
  vi.spyOn(apiClient, 'apiFetch').mockRejectedValue(new Error('Delete refused'));
  expect(await useStore.getState()[method](8)).toBe(false);
  expect(useStore.getState()).toMatchObject({ currentProjectId: 8, currentProjectRevision: 4, items: [{ id: 'kept' }], apiError: 'Delete refused' });
});

const canvasWith = (id, actions) => ({ document_version: 1, dpi: 203, width: 384, height: 384,
  items: [{ id, type: 'text', text: id, pageIndex: 0 }], __actions__: actions });
const opened = { action: 'loaded_project_id', project_id: 9, revision: 2, name: 'Jam' };

test('a design the assistant opens starts its own history and cannot be undone into the old one', () => {
  useStore.getState().hydrateCanvasState(canvasWith('mine', []), { currentProjectId: 8, currentProjectRevision: 4, resetHistory: true });
  applyAiCanvasResult(canvasWith('jam', [opened]));
  expect(useStore.getState()).toMatchObject({ currentProjectId: 9, currentProjectRevision: 2, isDocumentDirty: false, canUndo: false });
  useStore.getState().undo();
  expect(useStore.getState().items[0].id).toBe('jam');
});

test('a design the assistant opens waits while there are unsaved edits', () => {
  useStore.getState().setItems([{ id: 'mine', type: 'text' }]);
  applyAiCanvasResult(canvasWith('jam', [{ ...opened, edited: true }]));
  expect(useStore.getState()).toMatchObject({ currentProjectId: null, items: [{ id: 'mine' }], pendingProjectLoad: { summary: { name: 'Jam' } } });
  useStore.getState().confirmProjectLoad();
  // It was changed after opening, so it is not what the project holds.
  expect(useStore.getState()).toMatchObject({ currentProjectId: 9, items: [{ id: 'jam' }], isDocumentDirty: true });
});

test.each([[false, 'saved'], [true, 'dirty']])('the assistant saving the design keeps its history (edited after: %s)', (edited, saveStatus) => {
  vi.useFakeTimers();
  useStore.getState().setItems([{ id: 'mine', type: 'text' }]);
  vi.advanceTimersByTime(450);
  applyAiCanvasResult(canvasWith('mine', [{ action: 'detached_project' }, { action: 'saved_project_id', project_id: 9, revision: 1, edited }]));
  expect(useStore.getState()).toMatchObject({ currentProjectId: 9, currentProjectRevision: 1, isDocumentDirty: edited, saveStatus, canUndo: true });
  vi.runAllTimers(); vi.useRealTimers();
});

test('undo cannot make a design look saved when the assistant saved another state of it', () => {
  vi.useFakeTimers();
  useStore.getState().hydrateCanvasState(canvasWith('before', []), { currentProjectId: 8, currentProjectRevision: 4, resetHistory: true });
  applyAiCanvasResult(canvasWith('after', [{ action: 'saved_project_id', project_id: 8, revision: 5, edited: true }]));
  vi.advanceTimersByTime(450);
  useStore.getState().undo();
  expect(useStore.getState()).toMatchObject({ currentProjectRevision: 5, items: [{ id: 'before' }], isDocumentDirty: true, saveStatus: 'dirty' });
  vi.runAllTimers(); vi.useRealTimers();
});

test('the question about unsaved edits names the project that opens', () => {
  useStore.getState().setItems([{ id: 'mine', type: 'text' }]);
  const pendingName = () => useStore.getState().pendingProjectLoad.summary.name;
  applyAiCanvasResult(canvasWith('jam', [opened, { action: 'saved_project_id', name: 'Copy of Jam', project_id: 10, revision: 1 }]));
  expect(pendingName()).toBe('Copy of Jam');
  applyAiCanvasResult(canvasWith('jam', [opened, { action: 'detached_project' }]));
  expect(pendingName()).toBeUndefined();
});

test.each([[[]], [[{ ...opened, edited: true }]]])('a design the assistant starts afresh cannot overwrite the open project (after %j)', before => {
  useStore.getState().hydrateCanvasState(canvasWith('shipping', []), { currentProjectId: 8, currentProjectRevision: 4, resetHistory: true });
  applyAiCanvasResult(canvasWith('spices', [...before, { action: 'detached_project' }]));
  expect(useStore.getState()).toMatchObject({ currentProjectId: null, currentProjectRevision: null, isDocumentDirty: true, items: [{ id: 'spices' }] });
});

test('an old design opens with a layout for every page, as saving requires', () => {
  useStore.getState().hydrateCanvasState({ currentPage: 7, items: [{ id: 'a', type: 'text', pageIndex: 2 }] });
  expect(useStore.getState().pageLayouts.map(layout => layout.pageIndex)).toEqual([0, 2]);
  expect(useStore.getState().currentPage).toBe(0);
});
