import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Button, Stack, Text, VisuallyHidden } from '@mantine/core';
import { forwardRef, useId, useImperativeHandle, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useReorder } from '@shared/hooks/useReorder';
import { joinSegments, leadingPages, splitSegments, type Segment } from '../utils/remediationFigures';
import { BlockRow } from './BlockRow';
import { FigureBlock } from './FigureBlock';
import { FigureTray } from './FigureTray';
import { MarkdownEditor } from './MarkdownEditor';
import { RawBlock } from './RawBlock';

interface Block {
  id: string;
  segment: Segment;
}

export interface DraftPageHandle {
  insertText: (markdown: string) => void;
  insertFigure: (imageName: string, alt: string) => void;
}

interface DraftPageProps {
  jobId: string;
  page: number;
  markdown: string;
  ariaLabel: string;
  onChange: (markdown: string) => void;
}

export const DraftPage = forwardRef<DraftPageHandle, DraftPageProps>(function DraftPage(
  { jobId, page, markdown, ariaLabel, onChange },
  ref,
) {
  const { t } = useTranslation();
  const idPrefix = useId();
  const [blocks, setBlocks] = useState<Block[]>(() =>
    splitSegments(markdown).map((segment, index) => ({ id: `${idPrefix}:${index}`, segment })),
  );
  const lastFocusedId = useRef('');
  const newId = useRef(0);

  const markerPages = leadingPages(blocks.map((block) => block.segment));
  const markerBlocks = blocks.slice(0, markerPages.length);
  const movableBlocks = blocks.slice(markerBlocks.length);
  const placed = new Set<string>();
  blocks.forEach(({ segment }) => {
    if (segment.type === 'figure') placed.add(segment.imageName);
  });

  const commit = (next: Block[]) => {
    setBlocks(next);
    onChange(joinSegments(next.map((block) => block.segment)));
  };

  const reorder = useReorder(
    movableBlocks,
    (next) => commit([...markerBlocks, ...next]),
    (_block, position, total) => t('review.blocks.moved', { position, total }),
  );

  const updateBlock = (id: string, segment: Segment) =>
    commit(blocks.map((block) => (block.id === id ? { ...block, segment } : block)));

  const removeBlock = (id: string) => commit(blocks.filter((block) => block.id !== id));

  const insertSegment = (segment: Segment) => {
    const focusedIndex = blocks.findIndex((block) => block.id === lastFocusedId.current);
    let insertAt = blocks.length;
    if (focusedIndex >= 0) insertAt = focusedIndex + 1;
    newId.current += 1;
    const next = [...blocks];
    next.splice(insertAt, 0, { id: `${idPrefix}:new:${newId.current}`, segment });
    commit(next);
  };

  const insertFigure = (imageName: string, alt: string) =>
    insertSegment({ type: 'figure', imageName, figure: { alt } });

  useImperativeHandle(ref, () => ({
    insertText: (text) => insertSegment({ type: 'text', markdown: text }),
    insertFigure,
  }));

  const handleFocusCapture = (event: React.FocusEvent<HTMLDivElement>) => {
    const element = (event.target as HTMLElement).closest<HTMLElement>('[data-block-id]');
    if (element) lastFocusedId.current = element.dataset.blockId;
  };

  const labels = { figure: t('review.chips.figure'), raw: t('review.chips.math'), text: t('review.blocks.textLabel') };

  const renderSegment = (block: Block) => {
    const { id, segment } = block;
    if (segment.type === 'raw') {
      return <RawBlock key={id} markdown={segment.markdown} onChange={(next) => updateBlock(id, { type: 'raw', markdown: next })} />;
    }
    if (segment.type === 'figure') {
      return (
        <FigureBlock
          key={id}
          jobId={jobId}
          imageName={segment.imageName}
          figure={segment.figure}
          onChange={(figure) => updateBlock(id, { ...segment, figure })}
          onRemove={() => removeBlock(id)}
        />
      );
    }
    return (
      <MarkdownEditor
        key={id}
        value={segment.markdown}
        ariaLabel={ariaLabel}
        onChange={(next) => updateBlock(id, { type: 'text', markdown: next })}
      />
    );
  };

  return (
    <Stack gap="md" onFocusCapture={handleFocusCapture}>
      {markerPages.map((markerPage) => (
        <Text key={markerPage} variant="label">{t('review.blocks.pageLabel', { page: markerPage })}</Text>
      ))}
      <DndContext sensors={reorder.sensors} collisionDetection={closestCenter} onDragEnd={reorder.handleDragEnd}>
        <SortableContext items={movableBlocks.map((block) => block.id)} strategy={verticalListSortingStrategy}>
          {movableBlocks.map((block, index) => (
            <BlockRow
              key={block.id}
              id={block.id}
              index={index}
              total={movableBlocks.length}
              label={labels[block.segment.type]}
              onMove={reorder.move}
              onDelete={() => removeBlock(block.id)}
              onKeyDown={(event) => reorder.handleKeyDown(event, index)}
              setButtonRef={reorder.setButtonRef}
            >
              {renderSegment(block)}
            </BlockRow>
          ))}
        </SortableContext>
      </DndContext>
      <Button variant="default" onClick={() => insertSegment({ type: 'text', markdown: '' })}>
        {t('review.blocks.addBlock')}
      </Button>
      <FigureTray jobId={jobId} page={page} placed={placed} onAdd={(record) => insertFigure(record.image_name, record.alt_text)} />
      <VisuallyHidden role="status" aria-live="polite">
        {reorder.announcement}
      </VisuallyHidden>
    </Stack>
  );
});
