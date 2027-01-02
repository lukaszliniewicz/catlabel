import React, { lazy, useEffect, useState } from 'react';
import Sidebar from './components/Sidebar';
import Toolbar from './components/Toolbar';
import CanvasArea from './components/CanvasArea';
import CanvasCapture from './components/CanvasCapture';
import PropertiesPanel from './components/PropertiesPanel';
import DocumentRecovery from './components/DocumentRecovery';
import OutsideChangeNotice from './components/OutsideChangeNotice';
import PrintPanel from './components/PrintPanel';
import ProjectSwitchDialog from './components/ProjectSwitchDialog';
import TopBar from './components/TopBar';
import LazyFeature from './components/LazyFeature';
import HeadlessRenderer from './HeadlessRenderer';
import { useStore } from './store';
import { registerSiteTools, siteToolContext } from './utils/siteTools';

const OnboardingWizard = lazy(() => import('./components/OnboardingWizard'));
const HarnessConnection = lazy(() => import('./components/HarnessConnection'));
const AIConfigModal = lazy(() => import('./components/AIConfigModal'));
const LocalBatchRenderer = lazy(() => import('./components/LocalBatchRenderer'));

function App() {
  const [isHarnessOpen, setIsHarnessOpen] = useState(false);
  const [siteTools, setSiteTools] = useState({ state: 'unavailable', count: 0 });
  const theme = useStore((state) => state.theme);
  const fetchFonts = useStore((state) => state.fetchFonts);
  const settingsLoaded = useStore((state) => state.settingsLoaded);
  const onboardingComplete = useStore(state => state.onboardingComplete);
  const showOnboarding = useStore(state => state.showOnboarding);
  const showAiConfig = useStore((state) => state.showAiConfig);
  const setShowAiConfig = useStore((state) => state.setShowAiConfig);
  const isPreparingForPrint = useStore((state) => state.isPreparingForPrint);
  const pendingPrintJob = useStore(state => state.pendingPrintJob);
  const onLocalRenderComplete = useStore((state) => state.onLocalRenderComplete);
  const apiError = useStore((state) => state.apiError);
  const clearApiError = useStore((state) => state.clearApiError);
  const pendingProjectLoad = useStore(state => state.pendingProjectLoad);
  const completeOnboarding = useStore(state => state.completeOnboarding);
  const isHeadless = new URLSearchParams(window.location.search).get('mode') === 'headless';

  useEffect(() => {
    const context = siteToolContext(document.modelContext, navigator.modelContext);
    if (isHeadless || !context) return;
    const controller = new AbortController();
    let dispose;
    registerSiteTools(context, {
      signal: controller.signal,
      onChange: name => {
        if (name.startsWith('catlabel_design_') || name.startsWith('catlabel_category_')) useStore.getState().fetchProjects();
      },
    }).then(result => {
      if (controller.signal.aborted) result.dispose();
      else {
        dispose = result.dispose;
        setSiteTools({ state: result.enabled ? 'ready' : 'disabled', count: result.count });
      }
    }).catch(error => {
      if (!controller.signal.aborted) {
        console.warn('CatLabel site tools could not register.', error);
        setSiteTools({ state: 'failed', count: 0 });
      }
    });
    return () => { controller.abort(); dispose?.(); };
  }, [isHeadless]);

  useEffect(() => {
    if (isHeadless) return;
    const media = window.matchMedia('(max-width: 1279px)');
    const update = () => useStore.getState().setLayoutViewport(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, [isHeadless]);

  useEffect(() => {
    if (!isHeadless) {
      fetchFonts();
      const state = useStore.getState();
      state.fetchProjects();
      state.fetchAddresses();
      state.fetchPresets();
      state.fetchSettings().then(() => state.restorePrinterChoice());
    }
  }, [fetchFonts, isHeadless]);

  useEffect(() => {
    if (isHeadless || !document.fonts) return;
    const refresh = () => useStore.getState().refreshFonts();
    document.fonts.addEventListener('loadingdone', refresh);
    return () => document.fonts.removeEventListener('loadingdone', refresh);
  }, [isHeadless]);

  useEffect(() => {
    const root = window.document.documentElement;
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      const isDark = theme === 'auto' ? system.matches : theme === 'dark';
      root.classList.toggle('dark', isDark);
      root.classList.toggle('light', !isDark);
    };
    apply();
    system.addEventListener('change', apply);
    return () => system.removeEventListener('change', apply);
  }, [theme]);

  if (isHeadless) {
    return <HeadlessRenderer />;
  }

  return (
    <main className="flex h-screen w-full flex-col bg-neutral-50 dark:bg-neutral-900 text-neutral-900 dark:text-neutral-100 overflow-hidden font-sans transition-colors duration-300">
      <TopBar onOpenHarness={() => setIsHarnessOpen(true)} />
      <DocumentRecovery />
      <OutsideChangeNotice />
      <div className="relative flex min-h-0 flex-1">
        <Sidebar />
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <Toolbar />
          <CanvasArea />
        </div>
        <PropertiesPanel />
        <PrintPanel />
      </div>
      <CanvasCapture />
      {pendingProjectLoad && <ProjectSwitchDialog />}
      {apiError && (
        <div role="alert" className="fixed bottom-4 left-1/2 z-100 flex max-w-xl -translate-x-1/2 items-start gap-3 rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-900 shadow-xl dark:border-red-800 dark:bg-red-950 dark:text-red-100">
          <span className="flex-1 whitespace-pre-line">{apiError}</span>
          <button type="button" onClick={clearApiError} className="font-bold" aria-label="Dismiss error">×</button>
        </div>
      )}
      {isPreparingForPrint && <LazyFeature fallback={null} label="print preparation" onError={error => onLocalRenderComplete([], error, pendingPrintJob?.id)}><LocalBatchRenderer onComplete={onLocalRenderComplete} /></LazyFeature>}
      {settingsLoaded && (!onboardingComplete || showOnboarding) && <LazyFeature label="welcome setup" onClose={completeOnboarding}><OnboardingWizard /></LazyFeature>}
      {isHarnessOpen && <LazyFeature label="harness connection" onClose={() => setIsHarnessOpen(false)}><HarnessConnection onClose={() => setIsHarnessOpen(false)} siteTools={siteTools} /></LazyFeature>}
      {showAiConfig && <LazyFeature label="AI settings" onClose={() => setShowAiConfig(false)}><AIConfigModal onClose={() => setShowAiConfig(false)} /></LazyFeature>}
    </main>
  );
}

export default App;
