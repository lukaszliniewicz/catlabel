import React, { useState } from 'react';
import { useStore } from '../store';
import Dialog, { Field } from './Dialog';
import { inputClass, primaryButton, secondaryButton } from './styles';

/** List the folders with their full path, without one folder and what is inside it. */
const folderPaths = (categories, excludedId) => {
  const paths = [];
  const visit = (parentId, prefix) => categories.filter(folder => (folder.parent_id ?? null) === parentId && folder.id !== excludedId)
    .forEach(folder => {
      const path = `${prefix}${folder.name}`;
      paths.push({ id: folder.id, path });
      visit(folder.id, `${path} / `);
    });
  visit(null, '');
  return paths.sort((a, b) => a.path.localeCompare(b.path));
};

export default function MoveToFolderDialog({ node, onMove, onClose }) {
  const categories = useStore(state => state.categories);
  const isFolder = node.type === 'category';
  const [target, setTarget] = useState(String((isFolder ? node.parent_id : node.category_id) ?? ''));
  const [isMoving, setIsMoving] = useState(false);
  const [error, setError] = useState('');
  const move = async () => {
    setIsMoving(true);
    const isMoved = await onMove(node, target ? Number(target) : null);
    setIsMoving(false);
    if (isMoved) { onClose(); return; }
    const { apiError, clearApiError } = useStore.getState();
    setError(apiError || `${node.name} could not be moved.`);
    clearApiError();
  };
  return <Dialog title={`Move ${node.name}`} isBusy={isMoving} onClose={onClose} onSubmit={move} footer={<>
    <button type="button" disabled={isMoving} onClick={onClose} className={secondaryButton}>Cancel</button>
    <button type="submit" disabled={isMoving} className={primaryButton}>{isMoving ? 'Moving…' : 'Move'}</button>
  </>}>
    <Field label="Folder">
      <select value={target} onChange={event => setTarget(event.target.value)} className={inputClass}>
        <option value="">No folder</option>
        {folderPaths(categories, isFolder ? node.id : null).map(({ id, path }) => <option key={id} value={id}>{path}</option>)}
      </select>
    </Field>
    {error && <p role="alert" className="text-sm text-red-800 dark:text-red-300">{error}</p>}
  </Dialog>;
}
