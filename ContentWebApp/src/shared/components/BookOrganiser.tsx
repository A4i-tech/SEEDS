import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Box, Button, Group, Text, VisuallyHidden } from '@mantine/core';
import { useId, type KeyboardEvent, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useReorder } from '../hooks/useReorder';
import { useSortableRow } from '../hooks/useSortableRow';
import { MAX_PDF_MB } from '../utils/upload';
import classes from './BookOrganiser.module.css';

export interface OrganiserItem {
  id: string;
  name: string;
  sizeMb?: number;
}

interface BookOrganiserProps {
  items: OrganiserItem[];
  onChange: (items: OrganiserItem[]) => void;
  allowRemove: boolean;
}

// oxlint-disable-next-line react/only-export-components
export const sortByName = (items: OrganiserItem[]) =>
  [...items].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));

interface SortableRowProps {
  id: string;
  name: string;
  tooBig: boolean;
  describedBy: string | undefined;
  onKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
  children: ReactNode;
}

function SortableRow({ id, name, tooBig, describedBy, onKeyDown, children }: SortableRowProps) {
  const { t } = useTranslation();
  const { rowProps, handle } = useSortableRow(id, t('bookOrganiser.dragLabel', { name }));
  return (
    <Group
      component="li"
      wrap="nowrap"
      gap="md"
      className={classes.item}
      data-too-big={tooBig}
      aria-describedby={describedBy}
      onKeyDown={onKeyDown}
      {...rowProps}
    >
      {handle}
      {children}
    </Group>
  );
}

export function BookOrganiser({ items, onChange, allowRemove }: BookOrganiserProps) {
  const { t } = useTranslation();
  const idPrefix = useId();
  const total = items.length;
  const { announcement, setAnnouncement, move, focusAfter, handleKeyDown, handleDragEnd, setButtonRef, sensors } = useReorder(
    items,
    onChange,
    (item, position, count) => t('bookOrganiser.moved', { name: item.name, position, total: count }),
  );

  const remove = (index: number) => {
    const next = items.filter((_, i) => i !== index);
    const neighbour = next[Math.min(index, next.length - 1)];
    if (neighbour) focusAfter(neighbour.id, ['remove']);
    setAnnouncement(t('bookOrganiser.removed', { name: items[index].name, count: next.length }));
    onChange(next);
  };

  const sort = () => {
    setAnnouncement(t('bookOrganiser.sorted'));
    onChange(sortByName(items));
  };

  return (
    <div>
      <Group justify="space-between" align="center" mb="xs">
        <div>
          <Text fw={700}>{t('bookOrganiser.title')}</Text>
          <Text size="sm" c="dimmed">
            {t('bookOrganiser.hint')}
          </Text>
        </div>
        <Button variant="default" size="compact-md" onClick={sort}>
          {t('bookOrganiser.sort')}
        </Button>
      </Group>
      <Text size="sm" c="dimmed" mb="sm">
        {t('bookOrganiser.keyboardHint')}
      </Text>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
        <SortableContext items={items} strategy={verticalListSortingStrategy}>
          <Box component="ol" m={0} p={0} style={{ listStyle: 'none' }} aria-label={t('bookOrganiser.listLabel')}>
            {items.map((item, index) => {
              const { id, name, sizeMb = 0 } = item;
              const tooBig = sizeMb > MAX_PDF_MB;
              const problemId = `${idPrefix}-${id}-problem`;
              const isFirst = index === 0;
              const isLast = index === total - 1;
              return (
                <SortableRow
                  key={id}
                  id={id}
                  name={name}
                  tooBig={tooBig}
                  describedBy={tooBig ? problemId : undefined}
                  onKeyDown={(event) => handleKeyDown(event, index)}
                >
                  <Text component="span" fw={700} c="dimmed" miw="2ch" aria-hidden="true">
                    {index + 1}
                  </Text>
                  <Box flex={1} miw={0} style={{ overflowWrap: 'anywhere' }}>
                    <Text fw={600}>{name}</Text>
                    {sizeMb > 0 && (
                      <Text size="sm" c="dimmed">
                        {t('bookOrganiser.size', { size: sizeMb.toFixed(1) })}
                      </Text>
                    )}
                    {tooBig && (
                      <Text id={problemId} size="sm" fw={600} c="var(--seeds-badge-hard-text)">
                        {t('bookOrganiser.tooBig', { name, size: sizeMb.toFixed(1), limit: MAX_PDF_MB })}
                      </Text>
                    )}
                  </Box>
                  <Group gap="xs" wrap="nowrap">
                    <Button
                      variant="default"
                      size="compact-md"
                      ref={setButtonRef(id, 'up')}
                      disabled={isFirst}
                      aria-label={
                        isFirst
                          ? t('bookOrganiser.moveUpFirstLabel', { name })
                          : t('bookOrganiser.moveUpLabel', { name, position: index, total })
                      }
                      onClick={() => move(index, index - 1, ['up', 'down'])}
                    >
                      {t('bookOrganiser.moveUp')}
                    </Button>
                    <Button
                      variant="default"
                      size="compact-md"
                      ref={setButtonRef(id, 'down')}
                      disabled={isLast}
                      aria-label={
                        isLast
                          ? t('bookOrganiser.moveDownLastLabel', { name })
                          : t('bookOrganiser.moveDownLabel', { name, position: index + 2, total })
                      }
                      onClick={() => move(index, index + 1, ['down', 'up'])}
                    >
                      {t('bookOrganiser.moveDown')}
                    </Button>
                    {allowRemove && (
                      <Button
                        variant="default"
                        size="compact-md"
                        ref={setButtonRef(id, 'remove')}
                        aria-label={t('bookOrganiser.removeLabel', { name })}
                        onClick={() => remove(index)}
                      >
                        {t('bookOrganiser.remove')}
                      </Button>
                    )}
                  </Group>
                </SortableRow>
              );
            })}
          </Box>
        </SortableContext>
      </DndContext>
      <VisuallyHidden role="status" aria-live="polite">
        {announcement}
      </VisuallyHidden>
    </div>
  );
}
