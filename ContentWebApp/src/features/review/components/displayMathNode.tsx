import { Node } from '@tiptap/core';
import { NodeViewWrapper, ReactNodeViewRenderer, type NodeViewProps } from '@tiptap/react';
import { RawBlock } from './RawBlock';

function DisplayMathView({ node, updateAttributes }: NodeViewProps) {
  return (
    <NodeViewWrapper>
      <RawBlock latex={node.attrs.latex} onChange={(latex) => updateAttributes({ latex })} />
    </NodeViewWrapper>
  );
}

export const DisplayMathNode = Node.create({
  name: 'displayMath',
  group: 'block',
  atom: true,
  addAttributes() {
    return { latex: { default: '' } };
  },
  parseHTML() {
    return [{ tag: 'div[data-display-math]' }];
  },
  renderHTML() {
    return ['div', { 'data-display-math': '' }];
  },
  addNodeView() {
    return ReactNodeViewRenderer(DisplayMathView);
  },
  markdownTokenizer: {
    name: 'displayMath',
    level: 'block',
    start: (src: string) => src.search(/^\$\$/m),
    tokenize: (src: string) => {
      const match = /^\$\$([\s\S]*?)\$\$(?![^\n])/.exec(src);
      return match ? { type: 'displayMath', raw: match[0], latex: match[1] } : undefined;
    },
  },
  parseMarkdown: (token) => ({ type: 'displayMath', attrs: { latex: token.latex } }),
  renderMarkdown: (node) => `$$${node.attrs?.latex}$$`,
});
