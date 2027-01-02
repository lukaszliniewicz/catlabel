import React, { useState, useMemo, useId, useRef } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import limits from '../../../catlabel/data/resource_limits.json';
import { apiBlob, apiFetch } from '../utils/apiClient';
import ConfirmActionDialog from './ConfirmActionDialog';
import MoveToFolderDialog from './MoveToFolderDialog';
import ProjectActionsDialog from './ProjectActionsDialog';
import FileUploadButton from './FileUploadButton';
import {
  Folder, FolderInput, FolderOpen, FileText, MoreVertical,
  Copy, Download, Upload, Plus, Trash, Edit2, Save, Play
} from 'lucide-react';

// The form around a file takes a little room of its own.
const MAX_IMPORT_BYTES = limits.max_request_bytes - 65_536;

// --- Inline Edit Component ---
const InlineEdit = ({ initialValue, onSave, onCancel }) => {
  const [val, setVal] = useState(initialValue || '');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const inputRef = React.useRef(null);

  React.useEffect(() => {
    if (inputRef.current) {
      inputRef.current.focus();
      inputRef.current.select();
    }
  }, []);

  const submit = (finalVal) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    if (finalVal) onSave(finalVal);
    else onCancel();
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      submit(val.trim());
    } else if (e.key === 'Escape') {
      e.stopPropagation(); // Leave the name, not the drawer around it.
      submit('');
    }
  };

  return (
    <input
      aria-label="Project or folder name"
      ref={inputRef}
      value={val}
      onChange={(e) => setVal(e.target.value)}
      onKeyDown={handleKeyDown}
      onBlur={() => submit(val.trim() && val !== initialValue ? val.trim() : '')}
      className="flex-1 bg-white dark:bg-neutral-900 border border-blue-500 px-1 py-0.5 text-xs outline-hidden text-neutral-900 dark:text-white rounded-xs w-full"
      onClick={e => e.stopPropagation()}
      onDragStart={e => e.preventDefault()}
    />
  );
};

const moveDropped = (event, folderId, onMove) => {
  const data = event.dataTransfer.getData('application/catlabel-node');
  if (!data) return; // Something from outside, such as a file.
  const dragged = JSON.parse(data);
  const isItself = dragged.type === 'category' && dragged.id === folderId;
  if (!isItself && dragged.parent_id !== folderId) onMove(dragged, folderId);
};

const MenuItem = ({ icon: Icon, children, isDanger = false, ...button }) => <button type="button" {...button}
  className={`flex min-h-11 items-center gap-2 px-3 py-2 text-left text-xs ${isDanger ? 'text-red-600 hover:bg-red-50 dark:text-red-300 dark:hover:bg-red-900/20' : 'hover:bg-neutral-100 dark:text-white dark:hover:bg-neutral-800'}`}>
  <Icon size={12} /> {children}
</button>;
const MenuRule = () => <div className="my-1 h-px shrink-0 bg-neutral-100 dark:bg-neutral-800" />;

// --- Recursive Tree Node Component ---
const TreeNode = ({ node, level, onImport, onMove, focusedKey, onFocusNode }) => {
  const nodeId = useId();
  const nodeKey = `${node.type}-${node.id}`;
  const {
    currentProjectId, loadProject, updateProject, deleteProject,
    createCategory, updateCategory, deleteCategory, saveProject, duplicateProject
  } = useStore(useShallow((state) => ({
    currentProjectId: state.currentProjectId, loadProject: state.loadProject,
    updateProject: state.updateProject, deleteProject: state.deleteProject,
    createCategory: state.createCategory, updateCategory: state.updateCategory,
    deleteCategory: state.deleteCategory, saveProject: state.saveProject, duplicateProject: state.duplicateProject
  })));

  const [isOpen, setIsOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [menuCoords, setMenuCoords] = useState({ top: null, bottom: null, left: 0, maxHeight: 320 });
  const [isEditing, setIsEditing] = useState(false);
  const [creating, setCreating] = useState(null); // { type: 'category'|'project' }
  const [isDragOver, setIsDragOver] = useState(false);
  const [confirmation, setConfirmation] = useState(null);
  const [actionError, setActionError] = useState('');
  const [isMoving, setIsMoving] = useState(false);
  const actionTrigger = useRef(null);

  const isFolder = node.type === 'category';
  const isLoaded = !isFolder && currentProjectId === node.id;
  const parentId = (isFolder ? node.parent_id : node.category_id) ?? null;

  const handleExport = async () => {
    setMenuOpen(false);
    setActionError('');
    try {
      const source = isFolder ? `category_id=${node.id}` : `project_id=${node.id}`;
      const file = await apiBlob(`/api/export?${source}`, {}, { timeoutMs: 120_000 });
      const url = URL.createObjectURL(file);
      try {
        const link = document.createElement('a');
        link.href = url;
        link.download = `${node.name}.json`;
        link.click();
      } finally { setTimeout(() => URL.revokeObjectURL(url), 0); }
    } catch (error) { setActionError(`Export failed. ${error.message || 'The saved project could not be read.'}`); }
  };

  const requestConfirmation = type => {
    const state = useStore.getState();
    setMenuOpen(false);
    setConfirmation({ type, session: state.documentSessionId, revision: state.documentRevision,
      targetRevision: state.currentProjectId === node.id ? state.currentProjectRevision : node.revision,
      busy: false, error: '' });
  };
  const confirmAction = async () => {
    if (!confirmation || confirmation.busy) return;
    const state = useStore.getState();
    if (confirmation.type === 'overwrite' && (state.documentSessionId !== confirmation.session || state.documentRevision !== confirmation.revision)) {
      setConfirmation({ ...confirmation, error: 'The current design changed while confirmation was open. Cancel and reopen the action to review it again.' });
      return;
    }
    setConfirmation({ ...confirmation, busy: true, error: '' });
    try {
      const result = confirmation.type === 'overwrite'
        ? await updateProject(node.id, null, undefined, confirmation.targetRevision)
        : await (isFolder ? deleteCategory(node.id) : deleteProject(node.id));
      if (result === true) setConfirmation(null);
      else setConfirmation({ ...confirmation, busy: false, error: useStore.getState().apiError || 'The action failed. Your current design is still here.' });
    } catch (error) { setConfirmation({ ...confirmation, busy: false, error: error.message || 'The action failed.' }); }
  };

  const handleDragStart = (e) => {
    e.stopPropagation();
    e.dataTransfer.setData('application/catlabel-node', JSON.stringify({ id: node.id, type: node.type, parent_id: parentId }));
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragOver(isFolder);
  };

  const handleDragLeave = (e) => {
    e.stopPropagation();
    setIsDragOver(false);
  };

  // A folder takes what is dropped on it. On a project, it goes to the folder of that project.
  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragOver(false);
    moveDropped(e, isFolder ? node.id : parentId, onMove);
  };

  return (
    <div className="w-full">
      <div
        role="treeitem"
        id={nodeId}
        aria-label={node.name}
        aria-level={level + 1}
        aria-owns={isFolder && isOpen ? `${nodeId}-children` : undefined}
        tabIndex={focusedKey === nodeKey ? 0 : -1}
        onFocus={event => { if (event.target === event.currentTarget) onFocusNode(nodeKey); }}
        aria-expanded={isFolder ? isOpen : undefined}
        aria-current={isLoaded ? 'page' : undefined}
        className={`flex items-center justify-between py-1.5 px-2 group cursor-pointer border border-transparent transition-colors
          ${isLoaded ? 'bg-blue-50 dark:bg-blue-900/30 border-blue-200 dark:border-blue-800' : isDragOver ? 'bg-blue-100 dark:bg-blue-900/50 border-blue-300 dark:border-blue-600' : 'hover:bg-neutral-100 dark:hover:bg-neutral-800'}
        `}
        style={{ paddingLeft: `${level * 12 + 8}px` }}
        draggable={!isEditing}
        onDragStart={handleDragStart}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => {
          onFocusNode(nodeKey);
          if (isFolder) setIsOpen(!isOpen);
          else loadProject(node);
        }}
        onKeyDown={(event) => {
          if (event.target !== event.currentTarget) return;
          const row = event.currentTarget;
          const rows = [...row.closest('[role=tree]').querySelectorAll('[role=treeitem]')];
          const index = rows.indexOf(row);
          if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
            event.preventDefault();
            const target = event.key === 'Home' ? 0 : event.key === 'End' ? rows.length - 1 : Math.max(0, Math.min(rows.length - 1, index + (event.key === 'ArrowDown' ? 1 : -1)));
            rows[target]?.focus();
            return;
          }
          if (event.key === 'ArrowRight') {
            event.preventDefault();
            if (isFolder && !isOpen) setIsOpen(true);
            else if (isFolder) document.getElementById(`${nodeId}-children`)?.querySelector('[role=treeitem]')?.focus();
            return;
          }
          if (event.key === 'ArrowLeft') {
            event.preventDefault();
            if (isFolder && isOpen) setIsOpen(false);
            else document.getElementById(row.closest('[role=group]')?.getAttribute('aria-labelledby'))?.focus();
            return;
          }
          if (event.key !== 'Enter' && event.key !== ' ') return;
          event.preventDefault();
          if (isFolder) setIsOpen(!isOpen);
          else loadProject(node);
        }}
      >
        <div className="flex items-center gap-2 overflow-hidden">
          {isFolder ? (
            isOpen ? <FolderOpen size={14} className="text-blue-500 shrink-0" /> : <Folder size={14} className="text-blue-500 shrink-0" />
          ) : (
            <FileText size={14} className="text-neutral-500 shrink-0" />
          )}
          {isEditing ? (
            <InlineEdit
              initialValue={node.name}
              onSave={(val) => {
                isFolder ? updateCategory(node.id, val) : updateProject(node.id, val);
                setIsEditing(false);
              }}
              onCancel={() => setIsEditing(false)}
            />
          ) : (
            <span className={`text-xs truncate ${isLoaded ? 'font-bold text-blue-700 dark:text-blue-400' : 'text-neutral-700 dark:text-neutral-300'}`}>
              {node.name}
            </span>
          )}
        </div>

        <div onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            aria-label={`Actions for ${node.name}`}
            ref={actionTrigger}
            aria-haspopup="dialog"
            aria-expanded={menuOpen}
            onClick={(e) => {
              if (menuOpen) {
                setMenuOpen(false);
                return;
              }

              const rect = e.currentTarget.getBoundingClientRect();
              const menuWidth = 240;
              const viewportPadding = 8;
              const estimatedMenuHeight = 420;
              const availableBelow = window.innerHeight - rect.bottom - viewportPadding;
              const availableAbove = rect.top - viewportPadding;
              const renderAbove = availableBelow < estimatedMenuHeight && availableAbove > availableBelow;
              const leftPos = Math.max(
                viewportPadding,
                Math.min(rect.left, window.innerWidth - menuWidth - viewportPadding)
              );

              setMenuCoords({
                left: leftPos,
                top: renderAbove ? null : rect.bottom + 4,
                bottom: renderAbove ? window.innerHeight - rect.top + 4 : null,
                maxHeight: Math.max(140, renderAbove ? availableAbove : availableBelow)
              });
              setMenuOpen(true);
            }}
            className={`min-h-8 min-w-8 p-1 rounded-sm transition-colors ${menuOpen ? 'bg-neutral-200 dark:bg-neutral-700 text-neutral-900 dark:text-white' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 focus:opacity-100 text-neutral-400 hover:bg-neutral-200 dark:hover:bg-neutral-700'}`}
          >
            <MoreVertical size={14} />
          </button>

          {menuOpen && <ProjectActionsDialog name={node.name} coordinates={menuCoords} onClose={() => setMenuOpen(false)} returnFocusRef={actionTrigger}>
            {isFolder ? <>
              <MenuItem icon={Folder} onClick={() => { setMenuOpen(false); setIsOpen(true); setCreating({ type: 'category' }); }}>New subfolder</MenuItem>
              <MenuItem icon={Save} onClick={() => { setMenuOpen(false); setIsOpen(true); setCreating({ type: 'project' }); }}>Save current design here</MenuItem>
              <FileUploadButton label="Import package here" accept=".json" className="min-h-11 flex items-center gap-2 px-3 py-2 text-xs hover:bg-neutral-100 dark:hover:bg-neutral-800 text-left dark:text-white" onChange={event => { setMenuOpen(false); setIsOpen(true); onImport(event, node.id); }}><Upload size={12} /> Import here</FileUploadButton>
            </> : <>
              <MenuItem icon={Play} onClick={() => { setMenuOpen(false); loadProject(node); }}>Open</MenuItem>
              <MenuItem icon={Save} onClick={() => requestConfirmation('overwrite')}>Overwrite with current design</MenuItem>
              <MenuItem icon={Copy} onClick={() => { setMenuOpen(false); duplicateProject(node); }}>Duplicate</MenuItem>
            </>}
            <MenuRule />
            <MenuItem icon={Edit2} onClick={() => { setMenuOpen(false); setIsEditing(true); }}>Rename</MenuItem>
            <MenuItem icon={FolderInput} onClick={() => { setMenuOpen(false); setIsMoving(true); }}>Move to…</MenuItem>
            <MenuItem icon={Download} onClick={handleExport}>Export</MenuItem>
            <MenuRule />
            <MenuItem icon={Trash} isDanger onClick={() => requestConfirmation('delete')}>Delete</MenuItem>
          </ProjectActionsDialog>}
        </div>
      </div>

      {isMoving && <MoveToFolderDialog node={node} onMove={onMove} onClose={() => setIsMoving(false)} />}
      {actionError && <p role="alert" className="px-2 py-2 text-xs text-red-800 dark:text-red-300">{actionError}</p>}
      {confirmation && <ConfirmActionDialog title={confirmation.type === 'overwrite' ? `Overwrite ${node.name}?` : `Delete ${node.name}?`}
        message={confirmation.type === 'overwrite' ? 'Replace this saved project with the current canvas. Its previous document will be lost.' : isFolder ? 'Delete this folder and all its saved projects and subfolders. This cannot be undone. Your current canvas stays in the editor.' : 'Delete this saved project. This cannot be undone. Your current canvas stays in the editor.'}
        actionLabel={confirmation.type === 'overwrite' ? 'Overwrite saved project' : isFolder ? 'Delete folder and contents' : 'Delete saved project'}
        busy={confirmation.busy} error={confirmation.error} onConfirm={confirmAction}
        onClose={() => { if (!confirmation.busy) setConfirmation(null); }} returnFocusRef={actionTrigger} />}

      {isFolder && isOpen && node.children && (
        <div role="group" id={`${nodeId}-children`} aria-labelledby={nodeId} className="flex flex-col border-l border-neutral-100 dark:border-neutral-800 ml-3">
          {creating && (
            <div className="flex items-center gap-2 py-1.5 px-2" style={{ paddingLeft: `${(level + 1) * 12 + 8}px` }}>
              {creating.type === 'category' ? <Folder size={14} className="text-blue-500 shrink-0" /> : <FileText size={14} className="text-neutral-500 shrink-0" />}
              <InlineEdit
                initialValue=""
                onSave={(val) => {
                  creating.type === 'category' ? createCategory(val, node.id) : saveProject(val, node.id);
                  setCreating(null);
                }}
                onCancel={() => setCreating(null)}
              />
            </div>
          )}
          {node.children.map(child => (
            <TreeNode key={`${child.type}-${child.id}`} node={child} level={level + 1} onImport={onImport} onMove={onMove} focusedKey={focusedKey} onFocusNode={onFocusNode} />
          ))}
        </div>
      )}
    </div>
  );
};

function ProjectTree() {
  const [importError, setImportError] = useState('');
  const [isImporting, setIsImporting] = useState(false);
  const { projects, categories, createCategory, saveProject } = useStore(useShallow((state) => ({
    projects: state.projects, categories: state.categories,
    createCategory: state.createCategory, saveProject: state.saveProject
  })));
  const [creatingRoot, setCreatingRoot] = useState(null);
  const [isRootDragOver, setIsRootDragOver] = useState(false);
  const [focusedKey, setFocusedKey] = useState(null);

  const treeNodes = useMemo(() => {
    const rootNodes = [];
    const catMap = {};

    categories.forEach(c => {
      catMap[c.id] = { ...c, type: 'category', children: [] };
    });

    categories.forEach(c => {
      if (c.parent_id) {
        if (catMap[c.parent_id]) catMap[c.parent_id].children.push(catMap[c.id]);
      } else {
        rootNodes.push(catMap[c.id]);
      }
    });

    projects.forEach(p => {
      const pNode = { ...p, type: 'project' };
      if (p.category_id && catMap[p.category_id]) {
        catMap[p.category_id].children.push(pNode);
      } else {
        rootNodes.push(pNode);
      }
    });

    const sortNodes = (nodes) => {
      nodes.sort((a, b) => {
        if (a.type !== b.type) return a.type === 'category' ? -1 : 1;
        return a.name.localeCompare(b.name);
      });
      nodes.forEach(n => { if (n.children) sortNodes(n.children); });
    };
    sortNodes(rootNodes);

    return rootNodes;
  }, [projects, categories]);

  const hasFocusedNode = nodes => nodes.some(node => `${node.type}-${node.id}` === focusedKey || hasFocusedNode(node.children || []));
  const effectiveFocusedKey = hasFocusedNode(treeNodes) ? focusedKey : treeNodes[0] && `${treeNodes[0].type}-${treeNodes[0].id}`;

  const handleImport = async (e, targetCategoryId = null) => {
    const file = e.target.files[0];
    if (!file) return;

    if (isImporting) return;
    if (file.size > MAX_IMPORT_BYTES) {
      setImportError(`This file is larger than ${limits.max_request_bytes / 1024 ** 2} MB, the most that can be imported.`);
      return;
    }
    setImportError(''); setIsImporting(true);
    const formData = new FormData();
    formData.append("file", file);

    let url = '/api/import';
    if (targetCategoryId) url += `?target_category_id=${targetCategoryId}`;

    try {
      await apiFetch(url, { method: 'POST', body: formData }, { timeoutMs: 120_000 });
      await useStore.getState().fetchProjects();
    } catch (err) {
      console.error(err);
      setImportError(err.message || 'The project package could not be imported.');
    } finally { setIsImporting(false); }
  };

  const handleMove = ({ id, type }, folderId) => {
    const { updateCategory, updateProject } = useStore.getState();
    return type === 'category' ? updateCategory(id, undefined, folderId) : updateProject(id, undefined, folderId);
  };

  const handleRootDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setIsRootDragOver(false);
    moveDropped(e, null, handleMove);
  };

  return (
    <div className="flex flex-col gap-2 mt-2 w-full select-none">
      <div className="flex gap-1 mb-1">
        <button
          onClick={() => setCreatingRoot({ type: 'category' })}
          className="flex-1 flex items-center justify-center gap-1 bg-neutral-50 dark:bg-neutral-900 border border-neutral-200 dark:border-neutral-800 text-neutral-600 dark:text-neutral-400 py-1.5 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-xs font-medium"
        >
          <Plus size={12} /> Folder
        </button>
        <button
          onClick={() => setCreatingRoot({ type: 'project' })}
          className="flex-1 flex items-center justify-center gap-1 bg-neutral-50 dark:bg-neutral-900 border border-neutral-200 dark:border-neutral-800 text-neutral-600 dark:text-neutral-400 py-1.5 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-xs font-medium"
        >
          <Save size={12} /> Save as
        </button>
        <FileUploadButton label="Import project package" accept=".json" disabled={isImporting} className="min-h-8 flex-1 flex items-center justify-center gap-1 bg-neutral-50 dark:bg-neutral-900 border border-neutral-200 dark:border-neutral-800 text-neutral-600 dark:text-neutral-400 py-1.5 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-xs font-medium" onChange={event => handleImport(event, null)}><Upload size={12} /> Import</FileUploadButton>
      </div>

      {isImporting && <p role="status" className="text-xs">Importing project package…</p>}
      {importError && <p role="alert" className="text-xs text-red-800 dark:text-red-300">{importError}</p>}
      <div 
        role="tree" aria-label="Saved projects and folders"
        className={`flex flex-col flex-1 max-h-64 overflow-y-auto border border-neutral-100 dark:border-neutral-800 rounded-sm transition-colors ${isRootDragOver ? 'bg-blue-50/50 dark:bg-blue-900/10 border-blue-300 dark:border-blue-700' : 'bg-white dark:bg-neutral-950'}`}
        onDragOver={(e) => { e.preventDefault(); e.stopPropagation(); setIsRootDragOver(true); }}
        onDragLeave={(e) => { e.stopPropagation(); setIsRootDragOver(false); }}
        onDrop={handleRootDrop}
      >
        {creatingRoot && (
          <div className="flex items-center gap-2 py-1.5 px-2 pl-2">
            {creatingRoot.type === 'category' ? <Folder size={14} className="text-blue-500 shrink-0" /> : <FileText size={14} className="text-neutral-500 shrink-0" />}
            <InlineEdit
              initialValue=""
              onSave={(val) => {
                creatingRoot.type === 'category' ? createCategory(val, null) : saveProject(val, null);
                setCreatingRoot(null);
              }}
              onCancel={() => setCreatingRoot(null)}
            />
          </div>
        )}
        {treeNodes.length === 0 ? (
          <div className="text-xs text-neutral-400 text-center py-4 pointer-events-none">No projects saved yet. Drag items here to move them to the root.</div>
        ) : (
          treeNodes.map(node => (
            <TreeNode key={`${node.type}-${node.id}`} node={node} level={0} onImport={handleImport} onMove={handleMove} focusedKey={effectiveFocusedKey} onFocusNode={setFocusedKey} />
          ))
        )}
      </div>
    </div>
  );
}

// A list of hundreds of projects should not be drawn again at every change on the label.
export default React.memo(ProjectTree);
