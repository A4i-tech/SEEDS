import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { SortableContext, sortableKeyboardCoordinates, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Button, Stack, Text, VisuallyHidden } from '@mantine/core';
import { forwardRef, useId, useImperativeHandle, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useReorder } from '@shared/hooks/useReorder';
import { joinSegments, leadingPages, splitSegments, type Segment } from '../utils/remediationFigures';
import type { AltRecord } from '../api/review';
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
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const markerPages = leadingPages(blocks.map((block) => block.segment));
  const markerBlocks = blocks.slice(0, markerPages.length);
  const movableBlocks = blocks.slice(markerBlocks.length);
  const placed = useMemo(
    () =>
      new Set(
        blocks
          .map((block) => block.segment)
          .filter((segment): segment is Extract<Segment, { type: 'figure' }> => segment.type === 'figure')
          .map((segment) => segment.imageName),
      ),
    [blocks],
  );

  const reorder = useReorder(
    movableBlocks,
    (next) => {
      const combined = [...markerBlocks, ...next];
      setBlocks(combined);
      onChange(joinSegments(combined.map((block) => block.segment)));
    },
    (_block, position, total) => t('review.blocks.moved', { position, total }),
  );

  const updateBlock = (id: string, segment: Segment) => {
    const next = blocks.map((block) => (block.id === id ? { ...block, segment } : block));
    setBlocks(next);
    onChange(joinSegments(next.map((block) => block.segment)));
  };

  const removeBlock = (id: string) => {
    const next = blocks.filter((block) => block.id !== id);
    setBlocks(next);
    onChange(joinSegments(next.map((block) => block.segment)));
  };

  const insertSegment = (segment: Segment) => {
    const focusedIndex = blocks.findIndex((block) => block.id === lastFocusedId.current);
    const insertAt = focusedIndex + 1 || blocks.length;
    newId.current += 1;
    const next = [...blocks];
    next.splice(insertAt, 0, { id: `${idPrefix}:new:${newId.current}`, segment });
    setBlocks(next);
    onChange(joinSegments(next.map((block) => block.segment)));
  };

  const addFigure = (record: AltRecord) =>
    insertSegment({ type: 'figure', imageName: record.image_name, figure: { alt: record.alt_text } });

  useImperativeHandle(ref, () => ({
    insertText: (text) => insertSegment({ type: 'text', markdown: text }),
    insertFigure: (imageName, alt) => insertSegment({ type: 'figure', imageName, figure: { alt } }),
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

  const drop = ({ active, over }: DragEndEvent) => {
    if (over && active.id !== over.id) {
      reorder.move(
        movableBlocks.findIndex((block) => block.id === active.id),
        movableBlocks.findIndex((block) => block.id === over.id),
      );
    }
  };

  return (
    <Stack gap="md" onFocusCapture={handleFocusCapture}>
      {markerPages.map((markerPage) => (
        <Text key={markerPage} variant="label">{t('review.blocks.pageLabel', { page: markerPage })}</Text>
      ))}
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={drop}>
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
      <FigureTray jobId={jobId} page={page} placed={placed} onAdd={addFigure} />
      <VisuallyHidden role="status" aria-live="polite">
        {reorder.announcement}
      </VisuallyHidden>
    </Stack>
  );
});
