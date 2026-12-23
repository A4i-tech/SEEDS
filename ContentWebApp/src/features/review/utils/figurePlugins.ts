import type { Node } from '@milkdown/kit/prose/model';
import type { EditorView } from '@milkdown/kit/prose/view';
import { $nodeSchema, $remark, $view } from '@milkdown/kit/utils';
import type { Dispatch, SetStateAction } from 'react';
import { figureMarkdown, parseFigure } from './remediationFigures';

export interface FigurePortal {
  id: string;
  dom: HTMLElement;
  node: Node;
  view: EditorView;
  getPos: () => number | undefined;
}

interface MdastNode {
  type: string;
  children?: MdastNode[];
  position?: { start: { offset?: number }; end: { offset?: number } };
}

const figureRemark = $remark('figure', () => () => (tree, file) => {
  const walk = ({ children = [] }: MdastNode) =>
    children.forEach((child, i) => {
      if (child.type !== 'paragraph') return walk(child);
      const { start, end } = child.position!;
      const parsed = parseFigure(String(file.value).slice(start.offset, end.offset));
      if (parsed) {
        children[i] = { type: 'figure', imageName: parsed.imageName, ...parsed.figure, position: child.position } as MdastNode;
      }
    });
  walk(tree as MdastNode);
});

export const figureSchema = $nodeSchema('figure', () => ({
  group: 'block',
  atom: true,
  attrs: { imageName: { default: '' }, alt: { default: '' }, label: { default: '' } },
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
      state.addNode('html', undefined, figureMarkdown(attrs.imageName, attrs as { alt: string; label: string }));
    },
  },
}));

export function figurePlugins(setFigures: Dispatch<SetStateAction<FigurePortal[]>>) {
  const figureView = $view(figureSchema.node, () => (initial, view, getPos) => {
    const dom = document.createElement('div');
    const id = crypto.randomUUID();
    const show = (node: Node) =>
      setFigures((all) => [...all.filter((figure) => figure.id !== id), { id, dom, node, view, getPos }]);
    show(initial);
    return {
      dom,
      update: (node) => {
        if (node.type !== initial.type) return false;
        show(node);
        return true;
      },
      stopEvent: () => true,
      ignoreMutation: () => true,
      destroy: () => setFigures((all) => all.filter((figure) => figure.id !== id)),
    };
  });
  return [figureRemark, figureSchema, figureView].flat();
}
