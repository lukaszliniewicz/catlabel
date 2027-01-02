import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { beforeEach, afterEach, expect, test, vi } from 'vitest';
import AIAssistant from './AIAssistant';
import { useStore } from '../store';
import { useAiRequest } from './useAiRequestOwner';
import { serializeCanvasDocument } from '../domain/document';
const api = vi.hoisted(() => ({ handler: null, json: vi.fn() }));
vi.mock('../utils/apiClient', async importOriginal => ({ ...await importOriginal(), apiJson: api.json }));
let root, container;
const original = useStore.getState();
const canvas = (extra = {}) => ({ document_version: 1, dpi: 203, width: 384, height: 384,
  items: [{ id: 'new-text', type: 'text', text: 'AI result', x: 0, y: 0, size: 24 }], pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: null }], ...extra });
const chat = extra => ({ new_messages: [{ role: 'assistant', content: 'Reply received' }], canvas_state: canvas(extra), usage: { total_tokens: 10, prompt_tokens: 6, completion_tokens: 4, cost: 0.001 } });
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return { promise, resolve }; };
const settle = () => act(async () => {});
const click = async selector => { await act(() => container.querySelector(selector).click()); await settle(); };
const clickText = async text => { await act(() => [...container.querySelectorAll('button')].find(button => button.textContent.trim() === text).click()); await settle(); };
const send = async () => { await act(() => container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))); await settle(); };
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  api.json.mockReset();
  api.handler = url => url === '/api/ai/history' ? [] : { status: 'ok' };
  api.json.mockImplementation(async (url, init, options) => {
    const value = await api.handler(url, init, options);
    if (options?.validate && !options.validate(value)) throw new Error('Unexpected server response.');
    return value;
  });
  useStore.setState({ ...original, aiMode: 'live', aiInput: 'Design a label', aiMessages: [{ role: 'assistant', content: 'Welcome' }], aiConvId: 1, aiSessionVersion: 0,
    aiSessionUsage: { tokens: 0, promptTokens: 0, completionTokens: 0, cost: 0 }, aiExternalPrompt: '', aiExternalPromptContext: null,
    aiExternalIntent: 'Make a label', aiExternalResponse: '[{"tool":"add_text_element","arguments":{"text":"Sample"}}]', aiExternalError: '', aiExternalNotice: '', aiExternalResults: [],
    currentPage: 0, items: [], pageLayouts: [{ pageIndex: 0, htmlContent: '', activeTemplate: null }], selectedPrinter: null, selectedPrinterInfo: null,
    getStageB64: vi.fn(async () => 'data:image/png;base64,fixture'), printPages: vi.fn(), fetchProjects: vi.fn() }, true);
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(async () => { await act(() => { root.unmount(); useAiRequest.getState().cancel(); useAiRequest.setState({ notice: '' }); }); container.remove(); useStore.setState(original, true); vi.useRealTimers(); });
const mount = () => act(() => root.render(<AIAssistant />));

test.each(['edit', 'project', 'page', 'printer', 'mode', 'new-chat'])('a noncooperative late chat reply cannot alter the %s context', async change => {
  const response = deferred(); api.handler = url => url === '/api/ai/chat' ? response.promise : url === '/api/ai/history' ? [] : { status: 'ok' };
  await mount(); await send();
  const call = api.json.mock.calls.find(([url]) => url === '/api/ai/chat'); expect(call).toBeDefined();
  await act(() => {
    const state = useStore.getState();
    if (change === 'edit') state.addItem({ id: 'user-edit', type: 'text', text: 'Keep this' });
    if (change === 'project') state.hydrateCanvasState(canvas({ items: [{ id: 'other-project', type: 'text', text: 'Other' }] }), { resetHistory: true });
    if (change === 'page') state.setCurrentPage(2);
    if (change === 'printer') useStore.setState({ selectedPrinter: 'new-device' });
    if (change === 'mode') state.setAiMode('external');
    if (change === 'new-chat') state.resetAiChat();
  });
  expect(call[1].signal.aborted).toBe(true);
  const expected = { items: useStore.getState().items, revision: useStore.getState().documentRevision, messages: useStore.getState().aiMessages };
  await act(() => response.resolve(chat({ __actions__: [{ action: 'print' }] })));
  expect(useStore.getState().items).toEqual(expected.items); expect(useStore.getState().documentRevision).toBe(expected.revision);
  expect(useStore.getState().aiMessages).toEqual(expected.messages); expect(useStore.getState().printPages).not.toHaveBeenCalled();
  expect(api.json.mock.calls.filter(([url, init]) => url.includes('/history/') && init?.method === 'PUT')).toHaveLength(0);
});

test.each([[7, true], [null, false]])('a reply for project %s is dropped after Save as: %s', async (currentProjectId, isDropped) => {
  const response = deferred(); api.handler = url => url === '/api/ai/chat' ? response.promise : url === '/api/ai/history' ? [] : { status: 'ok' };
  useStore.setState({ currentProjectId });
  await mount(); await send();
  await act(() => useStore.setState({ currentProjectId: 8 }));
  expect(api.json.mock.calls.find(([url]) => url === '/api/ai/chat')[1].signal.aborted).toBe(isDropped);
  await act(() => response.resolve(chat()));
});

test('duplicate submits share one request and accepted replies apply only after acknowledged history save', async () => {
  const response = deferred(); api.handler = url => url === '/api/ai/chat' ? response.promise : url === '/api/ai/history' ? [] : { status: 'ok' };
  await mount(); await send(); await send(); expect(api.json.mock.calls.filter(([url]) => url === '/api/ai/chat')).toHaveLength(1);
  await act(() => response.resolve(chat())); await settle();
  expect(useStore.getState().items[0].text).toBe('AI result'); expect(useStore.getState().aiMessages.at(-1).content).toBe('Reply received');
  expect(useStore.getState().aiSessionUsage).toMatchObject({ tokens: 10, cost: 0.001 });
  expect(container.textContent).not.toContain('will not be applied');
  const call = api.json.mock.calls.find(([url]) => url === '/api/ai/chat'); expect(call[2].timeoutMs).toBeGreaterThan(300_000);
});

test('reset during eager conversation creation cannot attach the late id or call the provider', async () => {
  useStore.setState({ aiConvId: null }); const created = deferred();
  api.handler = (url, init) => url === '/api/ai/history' && init?.method === 'POST' ? created.promise : [];
  await mount(); await send(); await click('[title="New chat"]'); await act(() => created.resolve({ id: 22 }));
  expect(useStore.getState().aiConvId).toBeNull(); expect(api.json.mock.calls.some(([url]) => url === '/api/ai/chat')).toBe(false);
});

test('a malformed provider response fails visibly without hydrating the document', async () => {
  api.handler = url => url === '/api/ai/chat' ? { new_messages: [{}], canvas_state: { items: [] } } : [];
  await mount(); await send(); expect(container.textContent).toContain('Unexpected server response'); expect(useStore.getState().items).toEqual([]);
});

test('external prompts belong to the captured design and become unusable after an edit', async () => {
  useStore.setState({ aiMode: 'external' }); api.handler = () => ({ prompt: 'Owned prompt' });
  await mount(); await clickText('Generate prompt');
  expect(useStore.getState().aiExternalPrompt).toBe('Owned prompt');
  await act(() => useStore.getState().addItem({ id: 'later', type: 'text', text: 'New edit' }));
  const apply = [...container.querySelectorAll('button')].find(button => button.textContent.trim() === 'Apply tool calls');
  expect(apply.disabled).toBe(true); expect(container.textContent).toContain('Generate a fresh prompt');
  expect(api.json.mock.calls.some(([url]) => url === '/api/ai/manual/execute')).toBe(false);
});

test('an empty first external prompt shows its error before a response field exists', async () => {
  useStore.setState({ aiMode: 'external' }); api.handler = () => ({ prompt: '' }); await mount();
  await clickText('Generate prompt');
  expect(container.querySelector('[role="alert"]').textContent).toContain('Unexpected server response');
});

test('a late external prompt cannot attach to a replacement document', async () => {
  useStore.setState({ aiMode: 'external' }); const response = deferred(); api.handler = () => response.promise;
  await mount(); await clickText('Generate prompt');
  await act(() => useStore.getState().hydrateCanvasState(canvas(), { resetHistory: true }));
  await act(() => response.resolve({ prompt: 'Old prompt' }));
  expect(useStore.getState().aiExternalPrompt).toBe('');
  expect(container.textContent).toContain('reply will not be applied');
});

test('cancelling an external execution discards its late canvas and print action', async () => {
  useStore.setState({ aiMode: 'external' }); const response = deferred();
  api.handler = url => url.endsWith('prompt-builder') ? { prompt: 'Owned prompt' } : response.promise;
  await mount(); await clickText('Generate prompt'); await clickText('Apply tool calls'); await clickText('Cancel assistant request');
  await act(() => response.resolve({ canvas_state: canvas({ __actions__: [{ action: 'print' }] }), execution_results: [] }));
  expect(useStore.getState().items).toEqual([]); expect(useStore.getState().printPages).not.toHaveBeenCalled();
});

test('a deletion review is shown without issuing a delete request', async () => {
  useStore.setState({ aiMode: 'external' });
  api.handler = url => url.endsWith('prompt-builder') ? { prompt: 'Owned prompt' } : {
    canvas_state: canvas({ __actions__: [{ action: 'deletion_review_required', target_kind: 'folder', target_id: 8, name: 'Saved labels' }] }),
    execution_results: [{ index: 0, tool: 'delete_category', status: 'confirmation_required', result: 'Confirmation required: review Saved labels.' }]
  };
  await mount(); await clickText('Generate prompt'); await clickText('Apply tool calls');
  expect(container.textContent).toContain('No saved content was deleted by the assistant');
  expect(container.textContent).toContain('Needs confirmation');
  expect(api.json.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
});

test.each(['print', 'print_review_required'])('an accepted %s action requires visible print review', async action => {
  api.handler = url => url === '/api/ai/chat' ? chat({ __actions__: [{ action }] }) : url === '/api/ai/history' ? [] : { status: 'ok' };
  await mount(); await send();
  expect(container.textContent).toContain('The assistant has not sent a print job');
  expect(useStore.getState().items[0].text).toBe('AI result'); expect(useStore.getState().printPages).not.toHaveBeenCalled();
});

test('history deletion requires confirmation and cancellation preserves the conversation', async () => {
  api.handler = () => [{ id: 1, title: 'Saved chat' }]; await mount(); await settle();
  await click('[title="Chat history"]'); await click('[aria-label="Delete conversation Saved chat"]');
  const dialog = document.querySelector('[role="dialog"]'); expect(dialog).not.toBeNull();
  await act(() => [...dialog.querySelectorAll('button')].find(button => button.textContent === 'Cancel').click()); await settle();
  expect(useStore.getState().aiConvId).toBe(1); expect(api.json.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
});

test('visual review captures a fresh image for each round and stops after three follow-ups', async () => {
  vi.useFakeTimers(); api.handler = url => url === '/api/ai/chat' ? chat({ __actions__: [{ action: 'frontend_visual_preview' }] }) : url === '/api/ai/history' ? [] : { status: 'ok' };
  await mount(); await send();
  for (let index = 0; index < 5; index++) await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(api.json.mock.calls.filter(([url]) => url === '/api/ai/chat')).toHaveLength(4);
  expect(useStore.getState().getStageB64).toHaveBeenCalledTimes(4);
  expect(container.textContent).toContain('Visual review stopped after three rounds');
});

test('closing the panel does not stop the assistant, and its reply is there on return', async () => {
  const response = deferred(); api.handler = url => url === '/api/ai/chat' ? response.promise : url === '/api/ai/history' ? [] : { status: 'ok' };
  await mount(); await send(); await act(() => root.render(null));
  expect(api.json.mock.calls.find(([url]) => url === '/api/ai/chat')[1].signal.aborted).toBe(false);
  expect(useAiRequest.getState().busyKind).toBe('live');
  await act(() => response.resolve(chat())); await settle();
  expect(useStore.getState().items[0].text).toBe('AI result');
  await mount();
  expect(container.textContent).toContain('Reply received');
});

test('an answer in words leaves nothing to undo or to save', async () => {
  const sent = serializeCanvasDocument(useStore.getState());
  api.handler = url => url === '/api/ai/chat' ? { ...chat(), canvas_state: { ...sent, __project_id__: null } } : url === '/api/ai/history' ? [] : { status: 'ok' };
  const before = useStore.getState();
  await mount(); await send();
  expect(container.textContent).toContain('Reply received');
  expect(useStore.getState()).toMatchObject({ documentRevision: before.documentRevision, isDocumentDirty: before.isDocumentDirty, items: [] });
});

test('work done before an error is kept in the design and in the conversation', async () => {
  const done = [{ role: 'assistant', content: null, tool_calls: [{ id: '1' }] }, { role: 'tool', content: '{}' }];
  api.handler = url => url === '/api/ai/chat' ? { ...chat(), new_messages: done, error: 'Too many requests' } : url === '/api/ai/history' ? [] : { status: 'ok' };
  await mount(); await send();
  expect(useStore.getState().items[0].text).toBe('AI result');
  expect(useStore.getState().aiMessages.slice(-3)).toEqual([...done, { role: 'assistant', content: 'Error: Too many requests' }]);
  const saved = api.json.mock.calls.find(([url, init]) => url === '/api/ai/history/1' && init?.method === 'PUT');
  expect(JSON.parse(saved[1].body).messages.at(-1).content).toBe('Error: Too many requests');
});

test.each([
  [{ available: false, model: 'GPT' }, '--install-ai'],
  [{ available: true, model: null }, 'Choose an AI provider and a model']
])('what is missing is said before the first message: %j', async (runtime, hint) => {
  api.handler = url => url === '/api/ai/runtime' ? runtime : [];
  await mount();
  expect(container.textContent).toContain(hint);
  expect(container.querySelector('#ai-submit-btn').disabled).toBe(true);
  // The settings have been closed, so look again.
  api.handler = url => url === '/api/ai/runtime' ? { available: true, model: 'GPT' } : [];
  await act(() => useStore.setState({ showAiConfig: true })); await act(() => useStore.setState({ showAiConfig: false })); await settle();
  expect(container.textContent).toContain('Model: GPT');
  expect(container.querySelector('#ai-submit-btn').disabled).toBe(false);
});

test('a reply cannot load pictures or replace the editor', async () => {
  useStore.setState({ aiMessages: [{ role: 'assistant', content: '![Cat](https://example.invalid/cat.png) and [more](https://example.invalid/)' }] });
  await mount();
  const links = [...container.querySelectorAll('.markdown-body a')];
  expect(container.querySelector('.markdown-body img')).toBeNull();
  expect(links.map(link => [link.textContent, link.target, link.rel])).toEqual([
    ['Cat', '_blank', 'noopener noreferrer'], ['more', '_blank', 'noopener noreferrer']]);
});

test('a prompt is used up once its changes are in the design', async () => {
  useStore.setState({ aiMode: 'external' });
  api.handler = url => url.endsWith('prompt-builder') ? { prompt: 'Owned prompt' } : {
    canvas_state: canvas(), execution_results: [{ index: 0, tool: 'edit_design', status: 'success', result: 'Done' }] };
  await mount(); await clickText('Generate prompt'); await clickText('Apply tool calls');
  expect(useStore.getState()).toMatchObject({ aiExternalPrompt: '', aiExternalResponse: '' });
  expect(container.textContent).toContain('Processed 1 tool call(s)');
  expect(container.textContent).not.toContain('Generate a fresh prompt');
});

test('the label image is copied without fetching it, which the security policy forbids', async () => {
  const write = vi.fn(), fetched = vi.spyOn(globalThis, 'fetch');
  vi.stubGlobal('ClipboardItem', class { constructor(items) { this.items = items; } });
  vi.stubGlobal('navigator', { ...navigator, clipboard: { write } });
  useStore.setState({ aiMode: 'external', getStageB64: async () => 'data:image/png;base64,iVBORw0KGgo=' });
  api.handler = () => ({ prompt: 'Owned prompt' });
  await mount(); await clickText('Generate prompt'); await clickText('Copy image');
  expect(write.mock.calls[0][0][0].items['image/png'].type).toBe('image/png');
  expect(fetched).not.toHaveBeenCalled();
  vi.unstubAllGlobals(); fetched.mockRestore();
});
