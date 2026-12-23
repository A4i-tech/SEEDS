import { Alert } from '@mantine/core';
import { Crepe } from '@milkdown/crepe';
import { editorViewCtx, parserCtx } from '@milkdown/kit/core';
import { remarkPreserveEmptyLinePlugin } from '@milkdown/kit/preset/commonmark';
import { Selection } from '@milkdown/kit/prose/state';
import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { maskInline, parseFigure, unmaskInline, type FigureAttrs } from '../utils/remediationFigures';
import { editorPlugins, listEscapes, type PortalView } from './editorPlugins';
import { FigureBlock, FigureImage } from './FigureBlock';
import './crepe.css';
import classes from './MarkdownEditor.module.css';

const TOP_BAR_ITEMS = ['heading-selector', 'bold', 'italic', 'strikethrough', 'bullet-list', 'ordered-list', 'task-list', 'link', 'table', 'hr'];

export type InsertMarkdown = (markdown: string) => void;

function createCrepe(root: HTMLElement, value: string, ariaLabel: string, locale: Record<string, string>) {
  return new Crepe({
    root,
    defaultValue: maskInline(value),
    preserveSource: true,
    tabIndent: false,
    ariaLabel,
    locale,
    features: {
      [Crepe.Feature.ImageBlock]: false,
      [Crepe.Feature.TopBar]: true,
    },
    featureConfigs: {
      [Crepe.Feature.CodeMirror]: { languages: [] },
      [Crepe.Feature.BlockEdit]: {
        textGroup: { quote: null },
        advancedGroup: { image: null, codeBlock: null, math: null },
      },
      [Crepe.Feature.Toolbar]: {
        buildToolbar: (builder) => {
          builder.build().forEach((group) => {
            group.items = group.items.filter((item) => item.key !== 'code' && item.key !== 'latex');
          });
        },
      },
      [Crepe.Feature.TopBar]: {
        headingOptions: [null, 1, 2, 3, 4, 5, 6].map((level) => ({ level, label: locale[level ? `block.heading${level}` : 'block.paragraph'] })),
        buildTopBar: (builder) => {
          const groups = builder.build();
          groups.forEach((group) => {
            group.items = group.items.filter((item) => TOP_BAR_ITEMS.includes(item.key));
          });
          groups.splice(0, groups.length, ...groups.filter((group) => group.items.length > 0));
        },
      },
    },
  });
}

function inserter(crepe: Crepe): InsertMarkdown {
  let focused = false;
  crepe.editor.action((ctx) =>
    ctx.get(editorViewCtx).dom.addEventListener('focus', () => {
      focused = true;
    }),
  );
  return (markdown) =>
    crepe.editor.action((ctx) => {
      const view = ctx.get(editorViewCtx);
      const { doc, selection } = view.state;
      const { $to } = selection;
      const { lastChild } = doc;
      const end = lastChild?.type.name === 'paragraph' && !lastChild.childCount ? doc.content.size - lastChild.nodeSize : doc.content.size;
      const position = !focused ? end : $to.depth > 0 ? $to.after(1) : $to.pos;
      const { content } = ctx.get(parserCtx)(maskInline(markdown));
      const tr = view.state.tr.insert(position, content);
      view.dispatch(tr.setSelection(Selection.near(tr.doc.resolve(position + content.size), -1)));
      (view.nodeDOM(position) as HTMLElement).scrollIntoView({ block: 'nearest' });
    });
}

export function MarkdownEditor({
  jobId,
  value,
  onChange,
  onReady,
  ariaLabel,
}: {
  jobId: string;
  value: string;
  onChange: (markdown: string) => void;
  onReady: (insert?: InsertMarkdown) => void;
  ariaLabel: string;
}) {
  const { t } = useTranslation();
  const root = useRef<HTMLDivElement>(null);
  const change = useEffectEvent(onChange);
  const ready = useEffectEvent(onReady);
  const [portals, setPortals] = useState<PortalView[]>([]);
  const [error, setError] = useState('');

  useEffect(() => {
    const host = root.current!.appendChild(document.createElement('div'));
    const crepe = createCrepe(host, value, ariaLabel, t('review.editorTexts', { returnObjects: true }) as Record<string, string>);
    const chips = { math: t('review.chips.math'), figure: t('review.chips.figure') };
    let markdown = value.trimEnd();
    const onEdit = () => {
      const next = unmaskInline(crepe.getMarkdown()).trimEnd();
      if (next === markdown) return;
      markdown = next;
      change(next);
    };
    void crepe.editor.remove(remarkPreserveEmptyLinePlugin);
    crepe.editor.config(listEscapes).use(editorPlugins(setPortals, chips, onEdit));
    let disposed = false;
    const created = crepe.create().then(
      () => {
        if (!disposed) ready(inserter(crepe));
      },
      (reason) => {
        host.remove();
        setError(String(reason));
      },
    );
    return () => {
      disposed = true;
      ready(undefined);
      void created.then(() => crepe.destroy()).finally(() => host.remove());
    };
  }, []);

  return (
    <div ref={root} className={classes.editor}>
      {error && (
        <Alert color="red" title={t('review.editorFailed')}>
          {error}
        </Alert>
      )}
      {portals.map(({ id, dom, node, view, getPos }) => {
        const inline = node.type.name === 'html' && parseFigure(unmaskInline(node.attrs.value));
        return createPortal(
          inline ? (
            <FigureImage jobId={jobId} imageName={inline.imageName} alt={inline.alt} />
          ) : (
            <FigureBlock
              jobId={jobId}
              imageName={node.attrs.imageName}
              figure={node.attrs as FigureAttrs}
              onChange={(figure) => view.dispatch(view.state.tr.setNodeMarkup(getPos(), undefined, { ...node.attrs, ...figure }))}
              onRemove={() => {
                const pos = getPos();
                view.dispatch(view.state.tr.delete(pos, pos + node.nodeSize));
              }}
            />
          ),
          dom,
          String(id),
        );
      })}
    </div>
  );
}
