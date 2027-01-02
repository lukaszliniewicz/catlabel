import { serializeCanvasDocument } from '../domain/document';
import { useStore } from '../store';

export const buildAiCanvasSnapshot = state => ({
  ...serializeCanvasDocument(state), __project_id__: state.currentProjectId,
  __project_revision__: state.currentProjectRevision
});

const isSameDesign = (canvasState, state) => JSON.stringify(Object.fromEntries(
  Object.entries(canvasState).filter(([key]) => !key.startsWith('__'))
)) === JSON.stringify(serializeCanvasDocument(state));

const PROJECT_ACTIONS = new Set(['loaded_project_id', 'saved_project_id', 'detached_project']);

// The request owner must accept the response before this synchronous apply.
export function applyAiCanvasResult(canvasState, notify) {
  if (!canvasState) return false;
  const store = useStore.getState();
  const actions = canvasState.__actions__ || [];
  const opened = actions.find(({ action }) => action === 'loaded_project_id');
  // The assistant may open, clear and save in one go. The last step tells which project this is now.
  const project = actions.findLast(({ action }) => PROJECT_ACTIONS.has(action));
  if (opened) {
    // Another design takes over, with the same question about unsaved edits and a new history.
    const isSaved = project.project_id != null && !project.edited;
    store.loadProject({ id: project.project_id ?? null, name: project.name, revision: project.revision,
      canvas_state: canvasState, isSaved });
  } else {
    // An answer in words is no edit: nothing to undo, and nothing to save.
    if (!isSameDesign(canvasState, store)) store.hydrateCanvasState(canvasState);
    if (project?.project_id != null) store.adoptSavedProject(project.project_id, project.revision, !project.edited);
    else if (project) store.detachProject();
  }
  let previewRequested = false;
  for (const action of actions) {
    if (action.action === 'print' || action.action === 'print_review_required') notify?.('The assistant requested printing. Review the labels, copies and printer, then use Print to submit the job. The assistant has not sent a print job.');
    else if (action.action === 'refresh_projects') store.fetchProjects();
    else if (action.action === 'frontend_visual_preview') previewRequested = true;
    else if (action.action === 'deletion_review_required') notify?.(`The assistant requested deletion review for ${action.target_kind} “${action.name}” (ID ${action.target_id}). Open Projects → Actions → Delete to review and confirm. No saved content was deleted by the assistant.`);
  }
  return previewRequested;
}
