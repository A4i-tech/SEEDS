import { mergeAttributes } from '@tiptap/core';
import Heading from '@tiptap/extension-heading';

export const DemotedHeading = Heading.extend({
  renderHTML({ node, HTMLAttributes }) {
    return [
      `h${node.attrs.level}`,
      mergeAttributes(this.options.HTMLAttributes, HTMLAttributes, { 'aria-level': Math.min(node.attrs.level + 1, 6) }),
      0,
    ];
  },
});
