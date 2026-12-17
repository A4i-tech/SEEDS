import { Node, type ChainedCommands, type JSONContent } from '@tiptap/core';
import { DragHandle } from '@tiptap/extension-drag-handle-react';
import { Link } from '@tiptap/extension-link';
import { TableKit } from '@tiptap/extension-table';
import { Markdown } from '@tiptap/markdown';
import { useEditor, useEditorState } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { ActionIcon, Menu } from '@mantine/core';
import { RichTextEditor } from '@mantine/tiptap';
import { IconDots, IconGripVertical, IconPilcrow, IconTable } from '@tabler/icons-react';
import katex from 'katex';
import { forwardRef, useImperativeHandle, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { TOKEN, TOKEN_AT_START, describeRaw, maskRaw, tokenFor, unmaskRaw } from '../utils/rawTokens';
import { DisplayMathNode } from './displayMathNode';
import { FigureNode } from './figureNode';
import { FormulaEditor } from './FormulaEditor';
import classes from './MarkdownEditor.module.css';

const MORE_ACTIONS: { key: string; run: (chain: ChainedCommands) => ChainedCommands }[] = [
  { key: 'h4', run: (chain) => chain.toggleHeading({ level: 4 }) },
  { key: 'h5', run: (chain) => chain.toggleHeading({ level: 5 }) },
  { key: 'h6', run: (chain) => chain.toggleHeading({ level: 6 }) },
  { key: 'indent', run: (chain) => chain.sinkListItem('listItem') },
  { key: 'outdent', run: (chain) => chain.liftListItem('listItem') },
  { key: 'blockquote', run: (chain) => chain.toggleBlockquote() },
  { key: 'codeBlock', run: (chain) => chain.toggleCodeBlock() },
  { key: 'divider', run: (chain) => chain.setHorizontalRule() },
  { key: 'lineBreak', run: (chain) => chain.setHardBreak() },
  { key: 'unlink', run: (chain) => chain.unsetLink() },
];

function rawChip(label: (raw: string) => string, tokens: string[], editLabel: string, edit: (index: number) => void) {
  return Node.create({
    name: 'raw',
    group: 'inline',
    inline: true,
    atom: true,
    addAttributes() {
      return { index: { default: 0 }, version: { default: 0 } };
    },
    parseHTML() {
      return [{ tag: 'span[data-raw]' }];
    },
    renderHTML({ node }) {
      const index = Number(node.attrs.index);
      const raw = tokens[index];
      if (!raw.startsWith('$')) return ['span', { 'data-raw': index, class: classes.chip }, label(raw)];
      const chip = document.createElement('span');
      chip.dataset.raw = String(index);
      chip.className = `${classes.chip} ${classes.formula}`;
      chip.setAttribute('role', 'button');
      chip.tabIndex = 0;
      chip.setAttribute('aria-label', `${editLabel}: ${raw.slice(1, -1)}`);
      chip.innerHTML = katex.renderToString(raw.slice(1, -1), { throwOnError: false });
      chip.addEventListener('click', () => edit(index));
      chip.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') edit(index);
      });
      return chip;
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

export interface MarkdownEditorHandle {
  insertText: (markdown: string) => void;
  insertFigure: (imageName: string, alt: string) => void;
}

interface MarkdownEditorProps {
  jobId: string;
  value: string;
  onChange: (markdown: string) => void;
  ariaLabel: string;
}

export const MarkdownEditor = forwardRef<MarkdownEditorHandle, MarkdownEditorProps>(function MarkdownEditor(
  { jobId, value, onChange, ariaLabel },
  ref,
) {
  const { t } = useTranslation();
  const { text, tokens } = useMemo(() => {
    const masked: string[] = [];
    return { text: maskRaw(value, masked), tokens: masked };
  }, []);
  const [editing, setEditing] = useState(-1);
  const editor = useEditor({
    extensions: [
      StarterKit.configure({ underline: false, link: false }),
      Markdown,
      TableKit,
      Link.configure({ openOnClick: false, autolink: false, linkOnPaste: false }),
      FigureNode.configure({ jobId }),
      DisplayMathNode,
      rawChip((raw) => {
        const { kind, page } = describeRaw(raw);
        return kind === 'char' ? raw : t(`review.chips.${kind}`, { page });
      }, tokens, t('review.formula.edit'), setEditing),
    ],
    content: text,
    contentType: 'markdown',
    onUpdate: ({ editor: current }) => onChange(unmaskRaw(current.getMarkdown(), tokens)),
    editorProps: { attributes: { 'aria-label': ariaLabel } },
  });

  const insertAfterBlock = (content: JSONContent | JSONContent[]) => {
    const { $to } = editor.state.selection;
    editor.chain().focus().insertContentAt($to.depth > 0 ? $to.after(1) : $to.pos, content).run();
  };

  useImperativeHandle(ref, () => ({
    insertText: (markdown) => insertAfterBlock(editor.markdown!.parse(maskRaw(markdown, tokens)).content!),
    insertFigure: (imageName, alt) => insertAfterBlock({ type: 'figure', attrs: { imageName, alt, label: '' } }),
  }));

  const saveFormula = (latex: string) => {
    tokens[editing] = `$${latex}$`;
    editor.state.doc.descendants((node, pos) => {
      if (node.type.name === 'raw' && node.attrs.index === editing) {
        editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, version: node.attrs.version + 1 }));
      }
    });
    setEditing(-1);
  };

  const inTable = useEditorState({ editor, selector: ({ editor: current }) => current.isActive('table') });

  return (
    <RichTextEditor
      editor={editor}
      classNames={{ content: classes.content }}
      styles={{ toolbar: { zIndex: 3 } }}
      labels={{
        boldControlLabel: t('review.toolbar.bold'),
        italicControlLabel: t('review.toolbar.italic'),
        strikeControlLabel: t('review.toolbar.strike'),
        codeControlLabel: t('review.toolbar.code'),
        linkControlLabel: t('review.toolbar.link'),
        unlinkControlLabel: t('review.toolbar.unlink'),
        h1ControlLabel: t('review.toolbar.h1'),
        h2ControlLabel: t('review.toolbar.h2'),
        h3ControlLabel: t('review.toolbar.h3'),
        h4ControlLabel: t('review.toolbar.h4'),
        h5ControlLabel: t('review.toolbar.h5'),
        h6ControlLabel: t('review.toolbar.h6'),
        bulletListControlLabel: t('review.toolbar.bulletList'),
        orderedListControlLabel: t('review.toolbar.orderedList'),
        blockquoteControlLabel: t('review.toolbar.blockquote'),
        codeBlockControlLabel: t('review.toolbar.codeBlock'),
        hrControlLabel: t('review.toolbar.divider'),
        tableDeleteControlLabel: t('review.toolbar.tableDelete'),
        tableRowBeforeControlLabel: t('review.toolbar.rowBefore'),
        tableRowAfterControlLabel: t('review.toolbar.rowAfter'),
        tableRowDeleteControlLabel: t('review.toolbar.rowDelete'),
        tableColumnBeforeControlLabel: t('review.toolbar.columnBefore'),
        tableColumnAfterControlLabel: t('review.toolbar.columnAfter'),
        tableColumnDeleteControlLabel: t('review.toolbar.columnDelete'),
      }}
    >
      {editing >= 0 && (
        <FormulaEditor latex={tokens[editing].slice(1, -1)} displayMode={false} onSave={saveFormula} onClose={() => setEditing(-1)} />
      )}
      <RichTextEditor.Toolbar sticky>
        <RichTextEditor.ControlsGroup>
          <RichTextEditor.Bold />
          <RichTextEditor.Italic />
          <RichTextEditor.Strikethrough />
          <RichTextEditor.Code />
          <RichTextEditor.Link />
        </RichTextEditor.ControlsGroup>
        <RichTextEditor.ControlsGroup>
          <RichTextEditor.Control aria-label={t('review.toolbar.paragraph')} title={t('review.toolbar.paragraph')} onClick={() => editor.chain().focus().setParagraph().run()}>
            <IconPilcrow size={16} />
          </RichTextEditor.Control>
          <RichTextEditor.H1 />
          <RichTextEditor.H2 />
          <RichTextEditor.H3 />
        </RichTextEditor.ControlsGroup>
        <RichTextEditor.ControlsGroup>
          <RichTextEditor.BulletList />
          <RichTextEditor.OrderedList />
        </RichTextEditor.ControlsGroup>
        <RichTextEditor.ControlsGroup>
          <RichTextEditor.Control
            aria-label={t('review.toolbar.tableInsert')}
            title={t('review.toolbar.tableInsert')}
            onClick={() => editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()}
          >
            <IconTable size={16} />
          </RichTextEditor.Control>
        </RichTextEditor.ControlsGroup>
        <RichTextEditor.ControlsGroup>
          <Menu>
            <Menu.Target>
              <RichTextEditor.Control aria-label={t('review.toolbar.more')} title={t('review.toolbar.more')}>
                <IconDots size={16} />
              </RichTextEditor.Control>
            </Menu.Target>
            <Menu.Dropdown>
              {MORE_ACTIONS.map(({ key, run }) => (
                <Menu.Item key={key} onClick={() => run(editor.chain().focus()).run()}>
                  {t(`review.toolbar.${key}`)}
                </Menu.Item>
              ))}
            </Menu.Dropdown>
          </Menu>
        </RichTextEditor.ControlsGroup>
        {inTable && (
          <RichTextEditor.ControlsGroup>
            <RichTextEditor.TableRowBefore />
            <RichTextEditor.TableRowAfter />
            <RichTextEditor.TableRowDelete />
            <RichTextEditor.TableColumnBefore />
            <RichTextEditor.TableColumnAfter />
            <RichTextEditor.TableColumnDelete />
            <RichTextEditor.TableDelete />
          </RichTextEditor.ControlsGroup>
        )}
      </RichTextEditor.Toolbar>
      <DragHandle editor={editor}>
        <ActionIcon variant="subtle" color="gray" aria-label={t('review.blocks.dragHandle')}>
          <IconGripVertical aria-hidden="true" />
        </ActionIcon>
      </DragHandle>
      <RichTextEditor.Content />
    </RichTextEditor>
  );
});
