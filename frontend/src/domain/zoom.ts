import { WORKSPACE_PAD } from './geometry';

interface ZoomState {
  /** The chosen zoom, or null to follow the size of the window. */
  zoomScale: number | null;
  viewSize: { width: number; height: number };
  canvasWidth: number;
  canvasHeight: number;
}

const STEPS = [0.1, 0.25, 0.33, 0.5, 0.67, 0.75, 1, 1.25, 1.5, 2, 3, 4, 5];

const SMALLEST = 0.02;

export const limitZoom = (zoom: number): number => Math.max(SMALLEST, Math.min(5, zoom));

/** Show the whole width of a label. A long one scrolls down, because its text would become too small. */
const fitZoom = ({ viewSize, canvasWidth, canvasHeight }: Omit<ZoomState, 'zoomScale'>): number => {
  if (!viewSize.width || !viewSize.height) return 1;
  const across = viewSize.width / (canvasWidth + 2 * WORKSPACE_PAD);
  const down = viewSize.height / (canvasHeight + 2 * WORKSPACE_PAD);
  return Math.max(SMALLEST, Math.floor(Math.min(across, Math.max(1, down), 2) * 1000) / 1000);
};

export const currentZoom = (state: ZoomState): number => state.zoomScale ?? fitZoom(state);

export const nextZoom = (zoom: number, direction: 1 | -1): number => {
  const steps = direction > 0 ? STEPS : [...STEPS].reverse();
  return steps.find(step => (step - zoom) * direction > 0.01) ?? zoom;
};
