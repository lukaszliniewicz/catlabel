import React, { useState } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import ProjectTree from './ProjectTree';
import SavePresetModal from './SavePresetModal';
import PresetPickerModal from './PresetPickerModal';
import EditorDrawer from './EditorDrawer';
import { presetTitle } from '../domain/presets';
import {
  Archive, ChevronDown, ChevronRight, LayoutTemplate, Menu
} from 'lucide-react';

function SidebarButton({ icon: Icon, label, onClick, primary = false, collapsed, disabled = false }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={collapsed ? label : undefined}
      className={`w-full flex items-center ${collapsed ? 'justify-center' : 'justify-start'} gap-3 px-4 py-2.5 rounded-none transition-colors text-sm font-medium
        ${primary
          ? 'bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800 hover:bg-blue-100 dark:hover:bg-blue-900/40'
          : 'bg-transparent text-neutral-900 dark:text-white border border-neutral-300 dark:border-neutral-700 hover:bg-neutral-50 dark:hover:bg-neutral-900'}`}
    >
      <Icon size={16} className="shrink-0" />
      {!collapsed && <span className="truncate">{label}</span>}
    </button>
  );
}

export default function Sidebar() {
  const { isSidebarCollapsed, toggleSidebar, isNarrowLayout } = useStore(useShallow(state => ({
    isSidebarCollapsed: state.isSidebarCollapsed, toggleSidebar: state.toggleSidebar, isNarrowLayout: state.isNarrowLayout
  })));
  const [showProjects, setShowProjects] = useState(true);
  const [showSavePresetModal, setShowSavePresetModal] = useState(false);
  const [showPresetPicker, setShowPresetPicker] = useState(false);
  const { canvasWidth, canvasHeight, getPxToMm } = useStore(useShallow(state => ({
    canvasWidth: state.canvasWidth, canvasHeight: state.canvasHeight, getPxToMm: state.getPxToMm, dpi: state.currentDpi
  })));
  const activePreset = useStore(state => state.getActivePreset());
  const mm = px => Number(Number(getPxToMm(px)).toFixed(1));

  const content = (
    <div className={`${isSidebarCollapsed ? 'w-20' : 'w-72'} max-w-full h-full bg-white dark:bg-neutral-950 border-r border-neutral-200 dark:border-neutral-800 p-4 flex flex-col gap-6 z-10 overflow-y-auto overflow-x-hidden transition-all duration-300 shrink-0`}>
      <div className={`flex items-center ${isSidebarCollapsed ? 'justify-center' : 'justify-between'} mb-2`}>
        {!isSidebarCollapsed && <p aria-hidden="true" className="font-serif text-3xl tracking-tight text-neutral-900 dark:text-white">CatLabel.</p>}
        <button type="button" onClick={toggleSidebar} aria-label={isSidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} className="p-2 text-neutral-500 hover:text-neutral-900 dark:hover:text-white transition-colors shrink-0">
          <Menu size={24} />
        </button>
      </div>

      {!isSidebarCollapsed ? (
        <div className="space-y-3">
          <h2 className="text-sm font-semibold text-neutral-900 dark:text-white border-b border-neutral-100 dark:border-neutral-800 pb-2">Label size</h2>
          <button
            onClick={() => setShowPresetPicker(true)}
            className="w-full flex items-center justify-between bg-neutral-50 dark:bg-neutral-900 border border-neutral-300 dark:border-neutral-700 rounded-none p-2 text-xs text-neutral-900 dark:text-white hover:border-blue-500 transition-colors mb-2"
          >
            <span className="min-w-0 truncate pr-2">
              {mm(canvasWidth)} × {mm(canvasHeight)} mm{activePreset && `, ${presetTitle(activePreset)}`}
            </span>
            <ChevronDown size={14} className="text-neutral-500 shrink-0" />
          </button>

          <button
            onClick={() => setShowSavePresetModal(true)}
            className="w-full text-xs font-medium text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800 bg-blue-50 dark:bg-blue-900/20 py-1.5 hover:bg-blue-100 dark:hover:bg-blue-900/40 transition-colors"
          >
            Save this size
          </button>
        </div>
      ) : (
        <SidebarButton collapsed={isSidebarCollapsed} icon={LayoutTemplate} label="Label size" onClick={toggleSidebar} />
      )}

      {isSidebarCollapsed ? (
        <SidebarButton collapsed={isSidebarCollapsed} icon={Archive} label="Saved projects" onClick={toggleSidebar} />
      ) : (
        <div className="space-y-3">
          <button
            type="button"
            aria-expanded={showProjects}
            className="flex w-full items-center justify-between cursor-pointer border-b border-neutral-100 dark:border-neutral-800 pb-2 group"
            onClick={() => setShowProjects(!showProjects)}
          >
            <h2 className="text-sm font-semibold text-neutral-900 dark:text-white">Saved projects</h2>
            {showProjects ? (
              <ChevronDown size={14} className="text-neutral-400 group-hover:text-neutral-900 dark:group-hover:text-white transition-colors" />
            ) : (
              <ChevronRight size={14} className="text-neutral-400 group-hover:text-neutral-900 dark:group-hover:text-white transition-colors" />
            )}
          </button>

          {showProjects && (
            <ProjectTree />
          )}
        </div>
      )}

      {showSavePresetModal && (
        <SavePresetModal onClose={() => setShowSavePresetModal(false)} />
      )}
      {showPresetPicker && (
        <PresetPickerModal onClose={() => setShowPresetPicker(false)} />
      )}
    </div>
  );
  if (!isNarrowLayout) return content;
  return isSidebarCollapsed ? null : <EditorDrawer label="Projects and label sizes" side="left" width={288} onClose={toggleSidebar}>{content}</EditorDrawer>;
}
