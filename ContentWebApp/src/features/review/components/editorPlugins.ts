import { remarkStringifyOptionsCtx } from '@milkdown/kit/core';
import type { Ctx } from '@milkdown/kit/ctx';
import { htmlSchema, imageSchema } from '@milkdown/kit/preset/commonmark';
import { keymap } from '@milkdown/kit/prose/keymap';
import type { Node } from '@milkdown/kit/prose/model';
import { NodeSelection, Plugin, TextSelection, type Command } from '@milkdown/kit/prose/state';
import type { EditorView, NodeView } from '@milkdown/kit/prose/view';
import { $nodeSchema, $prose, $remark, $view } from '@milkdown/kit/utils';
import type { Dispatch, SetStateAction } from 'react';
import { figureMarkdown, parseFigure, unmaskInline, type FigureAttrs } from '../utils/remediationFigures';
import classes from './MarkdownEditor.module.css';

export interface PortalView {
  id: number;
  dom: HTMLElement;
  node: Node;
  view: EditorView;
  getPos: () => number;
}

type SetPortals = Dispatch<SetStateAction<PortalView[]>>;

interface MdastNode extends Partial<FigureAttrs> {
  type: string;
  children?: MdastNode[];
  position?: { start: { offset?: number }; end: { offset?: number } };
}

const LIST_MARKER = '(?:\\d+|[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+)';
const LIST_ESCAPES = [
  { character: '(', after: `${LIST_MARKER}[.)]\\s` },
  { character: ')', before: LIST_MARKER, after: '\\s' },
  { character: '.', before: LIST_MARKER, after: '\\s' },
].map((pattern) => ({ ...pattern, atBreak: true }));

export function listEscapes(ctx: Ctx) {
  ctx.update(remarkStringifyOptionsCtx, (options) => ({ ...options, unsafe: [...(options.unsafe ?? []), ...LIST_ESCAPES] }));
}

const figureRemark = $remark('figure', () => () => (tree, file) => {
  const walk = ({ children = [] }: MdastNode) =>
    children.forEach((child, i) => {
      if (child.type !== 'paragraph') return walk(child);
      const { start, end } = child.position!;
      const figure = parseFigure(String(file.value).slice(start.offset, end.offset));
      if (figure) children[i] = { type: 'figure', ...figure, position: child.position };
    });
  walk(tree as MdastNode);
});

const figureSchema = $nodeSchema('figure', () => ({
  group: 'block',
  atom: true,
  attrs: { imageName: {}, alt: { default: '' }, label: { default: '' } },
  parseDOM: [{ tag: 'figure[data-image-name]', getAttrs: (dom) => ({ ...dom.dataset }) }],
  toDOM: ({ attrs }) => ['figure', { 'data-image-name': attrs.imageName, 'data-alt': attrs.alt, 'data-label': attrs.label }],
  parseMarkdown: {
    match: ({ type }) => type === 'figure',
    runner: (state, { imageName, alt, label }, type) => {
      state.addNode(type, { imageName, alt, label });
    },
  },
  toMarkdown: {
    match: (node) => node.type.name === 'figure',
    runner: (state, { attrs }) => {
      state.addNode('html', undefined, figureMarkdown(attrs.imageName, attrs as FigureAttrs));
    },
  },
}));

const savableImageSchema = imageSchema.extendSchema((previous) => (ctx) => {
  const schema = previous(ctx);
  return { ...schema, parseDOM: schema.parseDOM!.map((rule) => ({ ...rule, tag: 'img[src]:not([src^="blob:"])' })) };
});

let nextPortalId = 0;

function portalView(
  setPortals: SetPortals,
  tag: 'div' | 'span',
  accepts: (node: Node) => boolean,
  initial: Node,
  view: EditorView,
  getPos: () => number | undefined,
): NodeView {
  const dom = document.createElement(tag);
  const id = nextPortalId++;
  const without = (all: PortalView[]) => all.filter((portal) => portal.id !== id);
  const show = (node: Node) =>
    setPortals((all) => [...without(all), { id, dom, node, view, getPos: () => getPos() as number }]);
  show(initial);
  return {
    dom,
    update: (node) => {
      if (!accepts(node)) return false;
      show(node);
      return true;
    },
    ignoreMutation: () => true,
    destroy: () => setPortals(without),
  };
}

const isInlineFigure = (node: Node) => parseFigure(unmaskInline(node.attrs.value)) !== undefined;

function moveBlock(direction: -1 | 1): Command {
  return (state, dispatch) => {
    const { doc, selection } = state;
    const { $from } = selection;
    let depth = $from.depth;
    while (depth > 1 && $from.node(depth).type.name !== 'list_item') depth -= 1;
    const picked = selection instanceof NodeSelection && (!depth || selection.node.type.name === 'list_item');
    if (!picked && !depth) return false;
    const node = picked ? selection.node : $from.node(depth);
    const start = picked ? selection.from : $from.before(depth);
    const end = start + node.nodeSize;
    const sibling = direction < 0 ? doc.resolve(start).nodeBefore : doc.resolve(end).nodeAfter;
    if (!sibling || (sibling.type.name === 'paragraph' && !sibling.childCount) || selection.to > end) return false;
    const target = direction < 0 ? start - sibling.nodeSize : start + sibling.nodeSize;
    const tr = state.tr.delete(start, end).insert(target, node);
    const shift = target - start;
    tr.setSelection(
      selection instanceof NodeSelection
        ? NodeSelection.create(tr.doc, selection.from + shift)
        : TextSelection.create(tr.doc, selection.anchor + shift, selection.head + shift),
    );
    dispatch?.(tr.scrollIntoView());
    return true;
  };
}

export function editorPlugins(setPortals: SetPortals, chips: { math: string; figure: string }, onEdit: () => void) {
  const figureView = $view(figureSchema.node, () => (node, view, getPos) => ({
    ...portalView(setPortals, 'div', () => true, node, view, getPos),
    stopEvent: (event) => !view.dragging || !/^(dragenter|dragover|drop)$/.test(event.type),
  }));
  const htmlView = $view(htmlSchema.node, () => (node, view, getPos) => {
    if (isInlineFigure(node)) return portalView(setPortals, 'span', isInlineFigure, node, view, getPos);
    const source = unmaskInline(node.attrs.value);
    const chip = /^<math\b/.test(source) ? chips.math : /^<image\b/.test(source) ? chips.figure : undefined;
    const dom = document.createElement('span');
    if (chip) {
      dom.className = classes.chip;
      dom.title = source;
    }
    dom.textContent = chip ?? source;
    return { dom };
  });
  const moveKeys = $prose(() => keymap({ 'Alt-ArrowUp': moveBlock(-1), 'Alt-ArrowDown': moveBlock(1) }));
  const editWatcher = $prose(
    () =>
      new Plugin({
        view: () => ({
          update: (view, previous) => {
            if (!view.state.doc.eq(previous.doc)) onEdit();
          },
        }),
      }),
  );
  return [savableImageSchema, figureRemark, figureSchema, figureView, htmlView, moveKeys, editWatcher].flat();
}
