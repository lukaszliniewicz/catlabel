import { afterEach, expect, test } from 'vitest';
import { readPreferences } from '../../utils/preferences';
import { useStore } from '../../store';

const original = useStore.getState();
afterEach(() => { useStore.setState(original, true); localStorage.clear(); });
const shown = () => {
  const { leftPanel, isInspectorOpen, isPrintPanelOpen } = useStore.getState();
  return [leftPanel, isInspectorOpen && 'inspector', isPrintPanelOpen && 'print'].filter(Boolean);
};

test('a wide window keeps the left panel, and smaller ones show one panel at a time', () => {
  const { setLayout, setLeftPanel, toggleInspector, setPrintPanelOpen } = useStore.getState();
  setLayout('small');
  expect(shown()).toEqual([]);
  setLeftPanel('data');
  setLayout('small');
  expect(shown()).toEqual(['data']);
  toggleInspector();
  expect(shown()).toEqual(['inspector']);
  setPrintPanelOpen(true);
  expect(shown()).toEqual(['print']);
  setLeftPanel('projects');
  expect(shown()).toEqual(['projects']);
  setLayout('wide');
  expect(shown()).toEqual(['add']);
  setLeftPanel(null);
  setLayout('medium');
  setLeftPanel('projects');
  setLayout('wide');
  expect(shown(), 'as it was left').toEqual([]);
  setLeftPanel('templates');
  expect(readPreferences().dockedPanel).toBe('templates');
});

test('only a new element opens its settings over the lower half of a phone', () => {
  const { setLayout, setLeftPanel, showElementSettings } = useStore.getState();
  setLayout('small'); setLeftPanel('data');
  showElementSettings();
  expect(shown()).toEqual(['data']);
  showElementSettings({ isNew: true });
  expect(shown()).toEqual(['inspector']);
  useStore.getState().setPrintPanelOpen(true);
  showElementSettings({ isNew: true });
  expect(shown()).toEqual(['inspector']);
});

test('only the panel that did its work closes', () => {
  const { setLayout, setLeftPanel, finishLeftPanel } = useStore.getState();
  setLayout('medium'); setLeftPanel('templates');
  finishLeftPanel('projects');
  expect(shown()).toEqual(['templates']);
  finishLeftPanel('templates');
  expect(shown()).toEqual([]);
});

test('pressing an element uncovers its settings next to the data or the assistant', () => {
  const { setLayout, setLeftPanel, setPrintPanelOpen, showElementSettings } = useStore.getState();
  setLayout('wide'); setLeftPanel('assistant'); setPrintPanelOpen(true);
  showElementSettings();
  expect(shown()).toEqual(['assistant']);
});
