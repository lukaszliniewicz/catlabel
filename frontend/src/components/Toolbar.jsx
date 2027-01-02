import LazyFeature from './LazyFeature';
import FileUploadButton from './FileUploadButton';
import useMediaImport from './useMediaImport';
import React, { useState, useRef, useEffect } from 'react';
import { useStore } from '../store';
import { useShallow } from 'zustand/react/shallow';
import { currentZoom, nextZoom } from '../domain/zoom';
import { apiFetch } from '../utils/apiClient';
import {
  Type, Calendar, Smile, Image as ImageIcon,
  Barcode, QrCode, Code, FileText, Wand2, ChevronDown, Package, Trash2,
  ZoomIn, ZoomOut, MoveUp, MoveDown, Combine, Ungroup, Shapes, Square, Circle, Minus,
  Undo2, Redo2, PanelRight
} from 'lucide-react';

const IconPicker = React.lazy(() => import('./IconPicker'));
const HtmlPickerModal = React.lazy(() => import('./HtmlPickerModal'));
const DateToolModal = React.lazy(() => import('./DateToolModal'));
const TemplateWizardModal = React.lazy(() => import('./TemplateWizardModal'));

const ToolButton = ({ icon: Icon, label, onClick, accept, onFileChange, active = false, children, disabled = false, className = '' }) => {
  const Component = accept ? FileUploadButton : 'button';
  return (
  <Component
    {...(accept ? { label, accept, onChange: onFileChange, disabled } : { type: 'button', disabled, 'aria-label': label })}
    onClick={disabled ? undefined : onClick}
    className={`relative group p-2.5 rounded transition-colors flex items-center justify-center ${className} ${
      disabled
        ? 'opacity-40 cursor-not-allowed text-neutral-400 dark:text-neutral-600'
        : active
          ? 'bg-neutral-100 dark:bg-neutral-800 text-neutral-900 dark:text-white cursor-pointer'
          : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-neutral-800 hover:text-neutral-900 dark:hover:text-white cursor-pointer'
    }`}
  >
    <Icon size={18} strokeWidth={2} />
    {children}
    <div className="absolute top-full mt-2 left-1/2 -translate-x-1/2 bg-neutral-900 dark:bg-white text-white dark:text-neutral-900 text-xs font-medium px-2.5 py-1.5 rounded-sm opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 pointer-events-none transition-opacity whitespace-nowrap z-60 shadow-md">
      {label}
    </div>
  </Component>
);
};

export default function Toolbar() {
  const mediaImport = useMediaImport();
  const {
    insertItem,
    clearCanvas,
    canvasWidth,
    canvasHeight,
    zoom,
    isFitted,
    setZoomScale,
    selectedId,
    selectedIds,
    moveItemZ,
    groupSelected,
    ungroupSelected,
    items,
    undo,
    redo,
    canUndo,
    canRedo,
    toggleProperties
  } = useStore(useShallow((state) => ({
    insertItem: state.insertItem, clearCanvas: state.clearCanvas, canvasWidth: state.canvasWidth,
    canvasHeight: state.canvasHeight, zoom: currentZoom(state), isFitted: state.zoomScale === null, setZoomScale: state.setZoomScale,
    selectedId: state.selectedId, selectedIds: state.selectedIds, moveItemZ: state.moveItemZ,
    groupSelected: state.groupSelected, ungroupSelected: state.ungroupSelected, items: state.items,
    undo: state.undo, redo: state.redo, canUndo: state.canUndo, canRedo: state.canRedo,
    toggleProperties: state.toggleProperties
  })));

  const [showIconPicker, setShowIconPicker] = useState(false);
  const [showHtmlPicker, setShowHtmlPicker] = useState(false);
  const [showDateModal, setShowDateModal] = useState(false);
  const [showGenDropdown, setShowGenDropdown] = useState(false);
  const [showShapeDropdown, setShowShapeDropdown] = useState(false);
  const [templates, setTemplates] = useState([]);
  const [selectedWizard, setSelectedWizard] = useState(null);

  const dropdownRef = useRef(null);
  const shapeDropdownRef = useRef(null);

  const selectedItem = items.find((item) => item.id === selectedId);

  useEffect(() => {
    apiFetch('/api/templates')
      .then((res) => res.json())
      .then((data) => setTemplates(data.templates || []))
      .catch((err) => {
        console.error('Failed to fetch templates:', err);
        useStore.setState({ apiError: err.message || 'Failed to load label templates.' });
      });
  }, []);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) {
        setShowGenDropdown(false);
      }
      if (shapeDropdownRef.current && !shapeDropdownRef.current.contains(event.target)) {
        setShowShapeDropdown(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, []);

  const handleAddText = () => {
    const defaultFont = useStore.getState().settings.default_font || 'RobotoCondensed.ttf';
    insertItem({
      type: 'text',
      text: 'Text',
      size: 24,
      weight: 700,
      font: defaultFont,
      width: canvasWidth,
      height: 40,
      align: 'center',
      verticalAlign: 'middle',
      padding: 0
    });
  };

  const handleAddHtml = (htmlContent) => {
    insertItem({
      type: 'html',
      html: htmlContent,
      width: canvasWidth,
      height: canvasHeight
    });
    setShowHtmlPicker(false);
  };

  const handleAddIcon = (base64Png) => {
    insertItem({
      type: 'image',
      src: base64Png,
      width: 100,
      height: 100
    });
    setShowIconPicker(false);
  };

  const handleAddBarcode = () => {
    insertItem({
      type: 'barcode',
      data: '123456789',
      barcode_type: 'code128',
      width: 300,
      height: 80
    });
  };

  const handleAddShape = (shapeType) => {
    insertItem({
      type: 'shape',
      shapeType,
      width: 100,
      height: shapeType === 'line' ? 4 : 100,
      fill: 'black',
      stroke: 'transparent',
      strokeWidth: 2
    });
    setShowShapeDropdown(false);
  };

  return (
    <div className="bg-white dark:bg-neutral-950 border-b border-neutral-200 dark:border-neutral-800 flex flex-wrap items-center justify-center px-4 py-2 gap-x-3 sm:gap-x-6 gap-y-2 shrink-0 z-20 min-h-[56px]">

      {/* Group: Basic Tools */}
      <div className="flex items-center gap-1">
        <ToolButton icon={Undo2} label="Undo (Ctrl+Z)" onClick={undo} active={false} component="button" disabled={!canUndo} />
        <ToolButton icon={Redo2} label="Redo (Ctrl+Y)" onClick={redo} active={false} component="button" disabled={!canRedo} />
        <div className="hidden sm:block w-px h-6 bg-neutral-200 dark:bg-neutral-800 mx-1" />
        <ToolButton icon={Type} label="Add text" onClick={handleAddText} />
        <ToolButton icon={Calendar} label="Add date" onClick={() => setShowDateModal(true)} />
      </div>

      <div className="hidden sm:block w-px h-6 bg-neutral-200 dark:bg-neutral-800" />

      {/* Group: Visuals */}
      <div className="flex items-center gap-1">
        <ToolButton icon={Smile} label="Icon only" onClick={() => setShowIconPicker(true)} />
        <ToolButton icon={ImageIcon} label="Upload image" accept="image/*" disabled={mediaImport.busy} onFileChange={mediaImport.importImage} />

        <div className="relative flex items-center" ref={shapeDropdownRef}>
          <ToolButton
            icon={Shapes}
            label="Shapes"
            onClick={() => setShowShapeDropdown(!showShapeDropdown)}
            active={showShapeDropdown}
          />
          {showShapeDropdown && (
            <div className="absolute top-full left-0 mt-2 w-36 bg-white dark:bg-neutral-900 border border-neutral-200 dark:border-neutral-800 rounded-md shadow-xl py-2 z-50">
              <button onClick={() => handleAddShape('rect')} className="w-full flex items-center gap-3 px-4 py-2.5 text-sm text-neutral-700 dark:text-neutral-300 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-left">
                <Square size={16} /> Rectangle
              </button>
              <button onClick={() => handleAddShape('circle')} className="w-full flex items-center gap-3 px-4 py-2.5 text-sm text-neutral-700 dark:text-neutral-300 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-left">
                <Circle size={16} /> Ellipse
              </button>
              <button onClick={() => handleAddShape('line')} className="w-full flex items-center gap-3 px-4 py-2.5 text-sm text-neutral-700 dark:text-neutral-300 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-left">
                <Minus size={16} /> Line
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="hidden md:block w-px h-6 bg-neutral-200 dark:bg-neutral-800" />

      {/* Group: View & Arrange */}
      <div className="flex items-center gap-1">
        <ToolButton icon={ZoomOut} label="Zoom out" onClick={() => setZoomScale(nextZoom(zoom, -1))} />
        <button type="button" aria-pressed={isFitted} onClick={() => setZoomScale(null)} title="Show the whole label"
          aria-label={`Show the whole label, now at ${Math.round(zoom * 100)}%`}
          className="min-w-13 rounded py-2 text-center text-sm tabular-nums text-neutral-700 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-800">
          {Math.round(zoom * 100)}%
        </button>
        <ToolButton icon={ZoomIn} label="Zoom in" onClick={() => setZoomScale(nextZoom(zoom, 1))} />
        <div className="w-px h-4 bg-neutral-200 dark:bg-neutral-800 mx-1" />
        <ToolButton icon={MoveUp} label="Bring forward" onClick={() => moveItemZ('up')} />
        <ToolButton icon={MoveDown} label="Send backward" onClick={() => moveItemZ('down')} />
        {selectedItem?.type === 'group' ? (
          <ToolButton icon={Ungroup} label="Ungroup" onClick={ungroupSelected} />
        ) : (
          <ToolButton icon={Combine} label="Group" onClick={groupSelected} active={selectedIds.length > 1} />
        )}
      </div>

      <div className="hidden lg:block w-px h-6 bg-neutral-200 dark:bg-neutral-800" />

      {/* Group: Data, Code & Generators */}
      <div className="flex items-center gap-1">
        <ToolButton icon={Barcode} label="Barcode" onClick={handleAddBarcode} />
        <ToolButton
          icon={QrCode}
          label="QR code"
          onClick={() => insertItem({
            type: 'qrcode',
            data: 'https://example.com',
            width: 120,
            height: 120
          })}
        />
        <div className="w-px h-4 bg-neutral-200 dark:bg-neutral-800 mx-1" />
        <ToolButton icon={Code} label="Custom HTML" onClick={() => setShowHtmlPicker(true)} />
        <ToolButton icon={FileText} label="Import PDF" accept="application/pdf" disabled={mediaImport.busy} onFileChange={mediaImport.importPdf} />

        {/* Generate / Smart Wizards Button - Now integrated smoothly */}
        <div className="relative flex items-center" ref={dropdownRef}>
          <ToolButton
            icon={Wand2}
            label="Wizards"
            onClick={() => setShowGenDropdown(!showGenDropdown)}
            active={showGenDropdown}
          >
            <ChevronDown
              size={12}
              className={`absolute right-1 bottom-1 pointer-events-none transition-transform ${showGenDropdown ? 'rotate-180' : ''}`}
            />
          </ToolButton>

          {showGenDropdown && (
            <div className="absolute top-full right-0 sm:left-0 mt-2 w-56 bg-white dark:bg-neutral-900 border border-neutral-200 dark:border-neutral-800 rounded-md shadow-xl py-2 z-50 max-h-96 overflow-y-auto">
              <div className="px-4 pb-2 mt-1 mb-2 border-b border-neutral-100 dark:border-neutral-800 text-xs font-medium text-neutral-600 dark:text-neutral-300">
                Layouts
              </div>
              {templates.filter((tpl) => tpl.category === 'Layout').map((tpl) => (
                <button
                  key={tpl.id}
                  onClick={() => { setSelectedWizard(tpl); setShowGenDropdown(false); }}
                  className="w-full flex items-center gap-3 px-4 py-2 text-sm text-neutral-700 dark:text-neutral-300 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-left"
                >
                  <Package size={16} className="text-blue-500" />
                  {tpl.name}
                </button>
              ))}

              <div className="px-4 pt-3 pb-2 mt-2 mb-2 border-y border-neutral-100 dark:border-neutral-800 text-xs font-medium text-neutral-600 dark:text-neutral-300">
                Dedicated
              </div>
              {templates.filter((tpl) => tpl.category === 'Dedicated').map((tpl) => (
                <button
                  key={tpl.id}
                  onClick={() => { setSelectedWizard(tpl); setShowGenDropdown(false); }}
                  className="w-full flex items-center gap-3 px-4 py-2 text-sm text-neutral-700 dark:text-neutral-300 hover:bg-neutral-100 dark:hover:bg-neutral-800 transition-colors text-left"
                >
                  <Package size={16} className="text-purple-500" />
                  {tpl.name}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="hidden sm:block w-px h-6 bg-neutral-200 dark:bg-neutral-800" />

      {/* Group: Actions */}
      <div className="flex items-center gap-1">
        <ToolButton icon={Trash2} label="Clear canvas" onClick={clearCanvas} />
        <ToolButton icon={PanelRight} label="Toggle properties panel" onClick={toggleProperties} />
      </div>

      {(mediaImport.message || mediaImport.error) && <div className="basis-full flex items-center justify-center gap-3 text-sm">
        {mediaImport.error ? <p role="alert" className="text-red-800 dark:text-red-300">{mediaImport.error}</p> : <p role="status">{mediaImport.message}</p>}
        {mediaImport.busy && <button type="button" className="min-h-11 px-3 underline" onClick={mediaImport.cancel}>Cancel import</button>}
      </div>}

      {/* Modals */}
        {showIconPicker && <LazyFeature label="icon picker" onClose={() => setShowIconPicker(false)}><IconPicker onClose={() => setShowIconPicker(false)} onSelect={handleAddIcon} /></LazyFeature>}
        {showHtmlPicker && <LazyFeature label="HTML templates" onClose={() => setShowHtmlPicker(false)}><HtmlPickerModal onClose={() => setShowHtmlPicker(false)} onSelect={handleAddHtml} /></LazyFeature>}
        {showDateModal && <LazyFeature label="date tool" onClose={() => setShowDateModal(false)}><DateToolModal onClose={() => setShowDateModal(false)} /></LazyFeature>}
        {selectedWizard && <LazyFeature label="template wizard" onClose={() => setSelectedWizard(null)}><TemplateWizardModal template={selectedWizard} onClose={() => setSelectedWizard(null)} /></LazyFeature>}
    </div>
  );
}
