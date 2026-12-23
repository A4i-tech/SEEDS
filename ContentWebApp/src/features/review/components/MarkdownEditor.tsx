import { Crepe } from '@milkdown/crepe';
import '@milkdown/crepe/theme/common/style.css';
import '@milkdown/crepe/theme/frame.css';
import { editorViewCtx, parserCtx } from '@milkdown/kit/core';
import { htmlSchema } from '@milkdown/kit/preset/commonmark';
import { Plugin } from '@milkdown/kit/prose/state';
import { $prose, $view } from '@milkdown/kit/utils';
import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { PAGE_MARKER } from '../utils/remediationPages';
import { FigureBlock } from './FigureBlock';
import { figurePlugins, type FigurePortal } from '../utils/figurePlugins';
import classes from './MarkdownEditor.module.css';

export function MarkdownEditor({
  ref,
  jobId,
  value,
  onChange,
  ariaLabel,
}: {
  ref: Ref<(markdown: string) => void>;
  jobId: string;
  value: string;
  onChange: (markdown: string) => void;
  ariaLabel: string;
}) {
  const { t } = useTranslation();
  const root = useRef<HTMLDivElement>(null);
  const editor = useRef<Crepe>(null);
  const change = useRef(onChange);
  useLayoutEffect(() => {
    change.current = onChange;
  });
  const [figures, setFigures] = useState<FigurePortal[]>([]);

  useEffect(() => {
    const host = root.current!.appendChild(document.createElement('div'));
    const crepe = new Crepe({
      root: host,
      defaultValue: value,
      preserveSource: true,
      ariaLabel,
      features: { [Crepe.Feature.ImageBlock]: false, [Crepe.Feature.TopBar]: true },
    });
    const htmlView = $view(htmlSchema.node, () => (node) => {
      const dom = document.createElement('span');
      const match = PAGE_MARKER.exec(node.attrs.value);
      const page = match?.[0] === node.attrs.value ? match![1] : undefined;
      if (page) dom.className = classes.chip;
      dom.textContent = page ? t('review.chips.page', { page }) : node.attrs.value;
      return { dom };
    });
    const onEdit = $prose(() => new Plugin({
      view: () => ({
        update: (view, previous) => {
          if (!view.state.doc.eq(previous.doc)) change.current(crepe.getMarkdown());
        },
      }),
    }));
    crepe.editor.use(figurePlugins(setFigures)).use(htmlView).use(onEdit);
    const created = crepe.create().then(() => {
      editor.current = crepe;
    });
    return () => {
      void created.then(() => crepe.destroy()).then(() => host.remove());
    };
  }, []);

  useImperativeHandle(ref, () => (markdown: string) => {
    editor.current!.editor.action((ctx) => {
      const view = ctx.get(editorViewCtx);
      const { $to } = view.state.selection;
      view.dispatch(view.state.tr.insert($to.depth > 0 ? $to.after(1) : $to.pos, ctx.get(parserCtx)(markdown).content));
    });
  });

  return (
    <div ref={root} className={classes.editor}>
      {figures.map(({ id, dom, node, view, getPos }) =>
        createPortal(
          <FigureBlock
            jobId={jobId}
            imageName={node.attrs.imageName}
            figure={{ alt: node.attrs.alt, label: node.attrs.label }}
            onChange={(figure) => view.dispatch(view.state.tr.setNodeMarkup(getPos()!, undefined, { ...node.attrs, ...figure }))}
            onRemove={() => view.dispatch(view.state.tr.delete(getPos()!, getPos()! + node.nodeSize))}
          />,
          dom,
          id,
        ),
      )}
    </div>
  );
}
