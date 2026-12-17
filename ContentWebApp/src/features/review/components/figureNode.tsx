import { Node } from '@tiptap/core';
import { NodeViewWrapper, ReactNodeViewRenderer, type NodeViewProps } from '@tiptap/react';
import { figureMarkdown, parseFigure } from '../utils/remediationFigures';
import { FigureBlock } from './FigureBlock';

function FigureView({ node, extension, updateAttributes, deleteNode }: NodeViewProps) {
  const { imageName, alt, label } = node.attrs;
  return (
    <NodeViewWrapper>
      <FigureBlock
        jobId={extension.options.jobId}
        imageName={imageName}
        figure={{ alt, label }}
        onChange={updateAttributes}
        onRemove={deleteNode}
      />
    </NodeViewWrapper>
  );
}

export const FigureNode = Node.create<{ jobId: string }>({
  name: 'figure',
  group: 'block',
  atom: true,
  addOptions() {
    return { jobId: '' };
  },
  addAttributes() {
    return { imageName: { default: '' }, alt: { default: '' }, label: { default: '' } };
  },
  parseHTML() {
    return [{ tag: 'figure[data-figure]' }];
  },
  renderHTML() {
    return ['figure', { 'data-figure': '' }];
  },
  addNodeView() {
    return ReactNodeViewRenderer(FigureView);
  },
  markdownTokenizer: {
    name: 'figure',
    level: 'block',
    start: (src: string) => src.search(/^!\[/m),
    tokenize: (src: string) => {
      const line = src.split('\n', 1)[0];
      const parsed = parseFigure(line);
      return parsed ? { type: 'figure', raw: line, imageName: parsed.imageName, ...parsed.figure } : undefined;
    },
  },
  parseMarkdown: (token) => ({ type: 'figure', attrs: { imageName: token.imageName, alt: token.alt, label: token.label } }),
  renderMarkdown: (node) => figureMarkdown(node.attrs?.imageName, node.attrs as { alt: string; label: string }),
});
