import { Node } from '@tiptap/core';
import { TableKit } from '@tiptap/extension-table';
import { Markdown } from '@tiptap/markdown';
import { useEditor } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { RichTextEditor } from '@mantine/tiptap';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { TOKEN, TOKEN_AT_START, describeRaw, maskRaw, tokenFor, unmaskRaw } from '../utils/rawTokens';
import classes from './MarkdownEditor.module.css';

function rawChip(label: (raw: string) => string, tokens: string[]) {
  return Node.create({
    name: 'raw',
    group: 'inline',
    inline: true,
    atom: true,
    addAttributes() {
      return { index: { default: 0 } };
    },
    parseHTML() {
      return [{ tag: 'span[data-raw]' }];
    },
    renderHTML({ node }) {
      const index = Number(node.attrs.index);
      return ['span', { 'data-raw': index, class: classes.chip }, label(tokens[index])];
    },
    markdownTokenizer: {
      name: 'raw',
      level: 'inline',
      start: (src: string) => src.search(TOKEN),
      tokenize: (src: string) => {
        const match = TOKEN_AT_START.exec(src);
        return match ? { type: 'raw', raw: match[0], index: Number(match[1]) } : undefined;
      },
    },
    parseMarkdown: (token) => ({ type: 'raw', attrs: { index: token.index } }),
    renderMarkdown: (node) => tokenFor(node.attrs?.index),
  });
}

export function MarkdownEditor({
  value,
  onChange,
  ariaLabel,
}: {
  value: string;
  onChange: (markdown: string) => void;
  ariaLabel: string;
}) {
  const { t } = useTranslation();
  const { text, tokens } = useMemo(() => maskRaw(value), []);
  const editor = useEditor({
    extensions: [
      StarterKit.configure({ underline: false, link: false }),
      Markdown,
      TableKit,
      rawChip((raw) => {
        const { kind, page } = describeRaw(raw);
        return kind === 'char' ? raw : t(`review.chips.${kind}`, { page });
      }, tokens),
    ],
    content: text,
    contentType: 'markdown',
    onUpdate: ({ editor: current }) => onChange(unmaskRaw(current.getMarkdown(), tokens)),
    editorProps: { attributes: { 'aria-label': ariaLabel } },
  });

  return (
    <RichTextEditor
      editor={editor}
      labels={{
        boldControlLabel: t('review.toolbar.bold'),
        italicControlLabel: t('review.toolbar.italic'),
        strikeControlLabel: t('review.toolbar.strike'),
        h1ControlLabel: t('review.toolbar.h1'),
        h2ControlLabel: t('review.toolbar.h2'),
        h3ControlLabel: t('review.toolbar.h3'),
        bulletListControlLabel: t('review.toolbar.bulletList'),
        orderedListControlLabel: t('review.toolbar.orderedList'),
      }}
    >
      <RichTextEditor.Toolbar>
        <RichTextEditor.ControlsGroup>
          <RichTextEditor.Bold />
          <RichTextEditor.Italic />
          <RichTextEditor.Strikethrough />
          <RichTextEditor.H1 />
          <RichTextEditor.H2 />
          <RichTextEditor.H3 />
          <RichTextEditor.BulletList />
          <RichTextEditor.OrderedList />
        </RichTextEditor.ControlsGroup>
      </RichTextEditor.Toolbar>
      <RichTextEditor.Content />
    </RichTextEditor>
  );
}
