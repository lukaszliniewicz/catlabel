import React, { memo, useDeferredValue, useMemo, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { useStore } from '../store';
import { buildTemplateHtml } from '../domain/normalization';
import { TEMPLATE_METADATA } from '../domain/templates';
import { formatDate } from '../domain/variables';
import HtmlLabel from './HtmlLabel';
import TemplateWizardModal from './TemplateWizardModal';
import { headingClass } from './styles';

const THUMBNAIL = { width: 112, height: 84 };
const GROUPS = [['Dedicated', 'For a purpose'], ['Layout', 'Simple layouts']];

/** Show what a template looks like on a label of the current size, with its own example values. */
const Thumbnail = memo(function Thumbnail({ template, width, height }) {
  const html = useMemo(() => {
    const today = formatDate(new Date(), 'YYYY-MM-DD');
    const examples = Object.fromEntries(template.fields.map(({ name, type, default: value }) => [name, value || (type === 'date' ? today : value)]));
    return buildTemplateHtml(template.id, examples, width, height);
  }, [template, width, height]);
  const scale = Math.min(THUMBNAIL.width / width, THUMBNAIL.height / height);
  return <span aria-hidden="true" className="grid place-items-center bg-neutral-100 dark:bg-neutral-800" style={{ height: THUMBNAIL.height + 16 }}>
    <span className="block overflow-hidden outline outline-neutral-300" style={{ width: width * scale, height: height * scale }}>
      <span className="pointer-events-none block origin-top-left" style={{ width, height, transform: `scale(${scale})` }}>
        <HtmlLabel html={html} width={width} height={height} />
      </span>
    </span>
  </span>;
});

/** Ready-made labels. Choosing one asks for its texts. */
export default function TemplatesPanel() {
  const size = useStore(useShallow(state => ({ width: state.canvasWidth, height: state.canvasHeight })));
  // Twelve pictures are not redrawn for every step of a size that is being dragged.
  const { width, height } = useDeferredValue(size);
  const [chosen, setChosen] = useState(null);
  return <div className="space-y-6">
    {GROUPS.map(([category, title]) => <section key={category}>
      <h3 className={`${headingClass} mb-2`}>{title}</h3>
      <div className="grid grid-cols-2 gap-2">
        {TEMPLATE_METADATA.filter(template => template.category === category).map(template =>
          <button key={template.id} type="button" title={template.description} onClick={() => setChosen(template)}
            className="border border-neutral-300 text-left text-sm hover:border-blue-700 dark:border-neutral-700 dark:hover:border-blue-400">
            <Thumbnail template={template} width={width} height={height} />
            <span className="block px-2 py-2 leading-snug">{template.name}</span>
          </button>)}
      </div>
    </section>)}
    {chosen && <TemplateWizardModal template={chosen} onClose={() => setChosen(null)} />}
  </div>;
}
