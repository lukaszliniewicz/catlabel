import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import ProjectTree from './ProjectTree';
import { useStore } from '../store';
import * as apiClient from '../utils/apiClient';
let root, container;
const original = useStore.getState();
beforeEach(() => { globalThis.IS_REACT_ACT_ENVIRONMENT = true; container = document.createElement('div'); document.body.append(container); root = createRoot(container); });
afterEach(async () => { await act(() => root.unmount()); container.remove(); useStore.setState(original, true); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.useRealTimers(); });
test('tree owns named nested rows and supports roving navigation without activating nested actions', async () => {
  const loadProject = vi.fn();
  useStore.setState({ projects: [{ id: 1, name: 'Child', category_id: 1 }, { id: 2, name: 'Root' }], categories: [{ id: 1, name: 'Folder' }], loadProject });
  await act(() => root.render(<ProjectTree />));
  const rows = () => [...container.querySelectorAll('[role=treeitem]')];
  const key = async (element, value) => act(() => element.dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true, cancelable: true })));
  expect(container.querySelector('[role=tree]').getAttribute('aria-label')).toBe('Saved projects and folders');
  expect(rows().map(row => row.tabIndex)).toEqual([0, -1]);
  await key(rows()[0], 'ArrowRight');
  expect(document.getElementById(rows()[0].getAttribute('aria-owns')).getAttribute('role')).toBe('group');
  await key(rows()[0], 'ArrowRight');
  expect(document.activeElement).toBe(rows()[1]);
  expect(rows().filter(row => row.tabIndex === 0)).toEqual([rows()[1]]);
  await key(rows()[1], 'ArrowLeft'); expect(document.activeElement).toBe(rows()[0]);
  await key(rows()[0], 'End'); expect(document.activeElement).toBe(rows()[2]);
  await key(rows()[2].querySelector('button'), 'Enter'); expect(loadProject).not.toHaveBeenCalled();
  await key(rows()[2], 'Enter'); expect(loadProject).toHaveBeenCalledOnce();
  await act(() => useStore.setState({ projects: [{ id: 1, name: 'Child', category_id: 1 }] }));
  expect(rows()[0].tabIndex).toBe(0);
});

const mountProject = async overrides => {
  useStore.setState({ projects: [{ id: 42, name: 'Saved', revision: 3 }], categories: [], ...overrides });
  await act(() => root.render(<ProjectTree />));
  await act(() => container.querySelector('[aria-label="Actions for Saved"]').click());
};
const choose = text => act(() => [...document.querySelectorAll('[role=dialog] button')].find(button => button.textContent.includes(text)).click());
test.each([['project', 'project_id=42'], ['folder', 'category_id=7']])('a %s is exported by the server and downloaded as it arrives', async (kind, source) => {
  vi.useFakeTimers();
  const file = new Blob(['{}']);
  const api = vi.spyOn(apiClient, 'apiBlob').mockResolvedValue(file);
  const url = class extends URL { static createObjectURL = vi.fn(() => 'blob:fixture'); static revokeObjectURL = vi.fn(); };
  vi.stubGlobal('URL', url);
  const names = [];
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () { names.push(this.download); });
  await mountProject(kind === 'folder' ? { projects: [], categories: [{ id: 7, name: 'Saved' }] } : {}); await choose('Export');
  expect(api.mock.calls[0][0]).toBe(`/api/export?${source}`);
  expect(url.createObjectURL).toHaveBeenCalledWith(file);
  expect(names).toEqual(['Saved.json']);
  await act(() => vi.advanceTimersByTime(1)); expect(url.revokeObjectURL).toHaveBeenCalledWith('blob:fixture');
});
test('an export that the server refuses says why and downloads nothing', async () => {
  vi.spyOn(apiClient, 'apiBlob').mockRejectedValue(new Error('Export smaller folders.'));
  const download = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  await mountProject(); await choose('Export');
  expect(container.querySelector('[role=alert]').textContent).toBe('Export failed. Export smaller folders.');
  expect(download).not.toHaveBeenCalled();
});

const folders = [{ id: 1, name: 'Shop' }, { id: 2, name: 'Jars', parent_id: 1 }, { id: 3, name: 'Post' }];
const openFolders = async () => {
  for (const name of ['Shop', 'Jars', 'Post']) await act(() => container.querySelector(`[role=treeitem][aria-label="${name}"]`)?.click());
};
test('what is dropped on a project goes to the folder of that project, and stays if it is there already', async () => {
  const updateProject = vi.fn(), updateCategory = vi.fn();
  useStore.setState({ updateProject, updateCategory, categories: folders,
    projects: [{ id: 1, name: 'Tea', category_id: 1 }, { id: 2, name: 'Salt', category_id: 1 }, { id: 3, name: 'Parcel', category_id: 3 }, { id: 4, name: 'Loose' }] });
  await act(() => root.render(<ProjectTree />)); await openFolders();
  const row = name => container.querySelector(`[role=treeitem][aria-label="${name}"]`);
  const drag = async (from, to) => {
    const data = {};
    const dataTransfer = { setData: (type, value) => { data[type] = value; }, getData: type => data[type] ?? '' };
    for (const [element, type] of [[row(from), 'dragstart'], [to, 'dragover'], [to, 'drop']]) {
      await act(() => element.dispatchEvent(Object.assign(new Event(type, { bubbles: true, cancelable: true }), { dataTransfer })));
    }
  };
  await drag('Tea', row('Tea')); await drag('Tea', row('Salt')); await drag('Tea', row('Shop')); await drag('Shop', row('Shop')); await drag('Shop', row('Tea'));
  expect(updateProject).not.toHaveBeenCalled(); expect(updateCategory).not.toHaveBeenCalled();
  await drag('Tea', row('Parcel')); await drag('Tea', row('Loose')); await drag('Tea', container.querySelector('[role=tree]')); await drag('Post', row('Jars'));
  expect(updateProject.mock.calls).toEqual([[1, undefined, 3], [1, undefined, null], [1, undefined, null]]);
  expect(updateCategory.mock.calls).toEqual([[3, undefined, 2]]);
});
test('a folder can be moved without dragging, but not into itself', async () => {
  const updateCategory = vi.fn(async () => { useStore.setState({ apiError: 'The server is away.' }); return false; });
  await mountProject({ projects: [], categories: [{ id: 9, name: 'Saved', parent_id: 3 }, { id: 10, name: 'Inside', parent_id: 9 }, ...folders], updateCategory }).catch(() => {});
  await openFolders();
  await act(() => container.querySelector('[aria-label="Actions for Saved"]').click()); await choose('Move to');
  const select = document.querySelector('[role=dialog] select');
  expect([...select.options].map(option => option.textContent)).toEqual(['No folder', 'Post', 'Shop', 'Shop / Jars']);
  expect(select.value).toBe('3');
  await act(() => { select.value = '2'; select.dispatchEvent(new Event('change', { bubbles: true })); });
  await act(() => document.querySelector('form').requestSubmit());
  expect(updateCategory).toHaveBeenCalledWith(9, undefined, 2);
  expect(document.querySelector('[role=dialog] [role=alert]').textContent).toBe('The server is away.');
  updateCategory.mockResolvedValue(true);
  await act(() => document.querySelector('form').requestSubmit());
  expect(document.querySelector('[role=dialog]')).toBeNull();
});
test('a copy of a project keeps its folder and leaves the open design alone', async () => {
  const canvas = { document_version: 1, items: [{ id: 'logo' }] };
  vi.spyOn(apiClient, 'apiJson').mockResolvedValue({ id: 42, name: 'Saved', canvas_state: canvas });
  const save = vi.spyOn(apiClient, 'apiFetch').mockResolvedValue({});
  await mountProject({ projects: [{ id: 42, name: 'Saved' }], fetchProjects: vi.fn() });
  const session = useStore.getState().documentSessionId;
  await choose('Duplicate');
  expect(save.mock.calls[0][0]).toBe('/api/projects');
  expect(JSON.parse(save.mock.calls[0][1].body)).toEqual({ name: 'Saved (copy)', category_id: null, canvas_state: canvas });
  expect(useStore.getState()).toMatchObject({ documentSessionId: session, currentProjectId: null });
});
test('overwrite has an explicit cancel and rejects intervening edits before any update', async () => {
  const update = vi.fn();
  await mountProject({ updateProject: update }); await choose('Overwrite with current design');
  await choose('Cancel'); expect(update).not.toHaveBeenCalled();
  await act(() => container.querySelector('[aria-label="Actions for Saved"]').click()); await choose('Overwrite with current design');
  await act(() => useStore.getState().setItems([{ id: 'new-edit', type: 'text' }]));
  await choose('Overwrite saved project');
  expect(update).not.toHaveBeenCalled();
  expect(document.querySelector('[role=dialog] [role=alert]').textContent).toContain('changed');
});
test('approved overwrite uses the frozen saved revision and retains contextual failure', async () => {
  const update = vi.fn(async () => { useStore.setState({ apiError: 'Saved revision conflict' }); return false; });
  await mountProject({ updateProject: update }); await choose('Overwrite with current design'); await choose('Overwrite saved project');
  expect(update).toHaveBeenCalledWith(42, null, undefined, 3);
  expect(document.querySelector('[role=dialog] [role=alert]').textContent).toBe('Saved revision conflict');
  expect([...document.querySelectorAll('[role=dialog] button')].every(button => !button.disabled)).toBe(true);
});
test('delete is only called after the explicit destructive choice', async () => {
  const remove = vi.fn().mockResolvedValue(true);
  await mountProject({ deleteProject: remove }); await choose('Delete'); await choose('Cancel'); expect(remove).not.toHaveBeenCalled();
  await act(() => container.querySelector('[aria-label="Actions for Saved"]').click()); await choose('Delete'); await choose('Delete saved project');
  expect(remove).toHaveBeenCalledWith(42); expect(document.querySelector('[role=dialog]')).toBeNull();
});

test('a file that the server would refuse is not sent', async () => {
  const send = vi.spyOn(apiClient, 'apiFetch');
  await act(() => root.render(<ProjectTree />));
  const input = container.querySelector('input[type=file]');
  Object.defineProperty(input, 'files', { value: [{ name: 'backup.json', size: 64 * 1024 ** 2 }] });
  await act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
  expect(container.querySelector('[role=alert]').textContent).toContain('larger than 64 MB');
  expect(send).not.toHaveBeenCalled();
});
test('package import uses a named button and retains a contextual failure', async () => {
  vi.spyOn(apiClient, 'apiFetch').mockRejectedValue(new Error('Invalid package'));
  await act(() => root.render(<ProjectTree />));
  const control = container.querySelector('button[aria-label="Import project package"]'); expect(control.type).toBe('button');
  const input = container.querySelector('input[type=file]');
  Object.defineProperty(input, 'files', { value: [new File(['{}'], 'fixture.json', { type: 'application/json' })] });
  await act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
  expect(container.querySelector('[role=alert]').textContent).toBe('Invalid package'); expect(control.disabled).toBe(false);
});

test('the focused row alone has its button in the tab order, and keys rename, delete and open the menu', async () => {
  useStore.setState({ projects: [{ id: 1, name: 'Tea' }, { id: 2, name: 'Salt' }], categories: [] });
  await act(() => root.render(<ProjectTree />));
  const row = name => container.querySelector(`[role=treeitem][aria-label="${name}"]`);
  const key = value => act(() => row('Tea').dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true, cancelable: true })));
  await act(() => row('Tea').focus());
  expect([...container.querySelectorAll('[role=treeitem] button')].map(button => button.tabIndex)).toEqual([-1, 0]);
  await key('F2');
  expect(row('Tea').querySelector('input').value).toBe('Tea');
  const rename = vi.fn();
  useStore.setState({ updateProject: rename });
  const inField = value => act(() => row('Tea').querySelector('input').dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true, cancelable: true })));
  await inField('Escape');
  expect(document.activeElement).toBe(row('Tea'));
  expect(rename).not.toHaveBeenCalled();
  await key('F2'); await inField('Enter');
  expect(document.activeElement).toBe(row('Tea'));
  expect(rename.mock.calls).toEqual([[1, 'Tea']]);
  await act(() => row('Tea').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true })));
  expect(document.querySelector('[role=dialog]').getAttribute('aria-label')).toBe('Actions for Tea');
  await choose('Close actions');
  await key('Delete');
  expect(document.querySelector('[role=dialog]').textContent).toContain('Delete Tea?');
});

test('folders stay open when the panel is closed and opened again', async () => {
  useStore.setState({ projects: [{ id: 1, name: 'Tea', category_id: 1 }], categories: folders, openFolders: [] });
  await act(() => root.render(<ProjectTree />)); await openFolders();
  await act(() => root.render(null));
  await act(() => root.render(<ProjectTree />));
  expect(container.querySelector('[role=treeitem][aria-label="Tea"]')).toBeTruthy();
});
