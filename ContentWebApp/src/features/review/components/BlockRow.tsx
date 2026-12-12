import { ActionIcon, Box, Button, Group, Menu, Stack } from '@mantine/core';
import { IconGripVertical } from '@tabler/icons-react';
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import type { KeyboardEvent, ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import type { ReorderAction } from '@shared/hooks/useReorder';
import classes from './BlockRow.module.css';

interface BlockRowProps {
  id: string;
  index: number;
  total: number;
  label: string;
  onMove: (from: number, to: number, focus?: ReorderAction[]) => void;
  onDelete: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
  setButtonRef: (id: string, action: ReorderAction) => (el: HTMLButtonElement | null) => void;
  children: ReactNode;
}

export function BlockRow({ id, index, total, label, onMove, onDelete, onKeyDown, setButtonRef, children }: BlockRowProps) {
  const { t } = useTranslation();
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging, isOver } = useSortable({ id });
  const isFirst = index === 0;
  const isLast = index === total - 1;
  return (
    <Stack
      ref={setNodeRef}
      gap="sm"
      className={classes.item}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      data-block-id={id}
      data-dragging={isDragging}
      data-drop-target={isOver && !isDragging}
      onKeyDown={onKeyDown}
    >
      <Group gap="xs" wrap="wrap" align="center">
        <ActionIcon variant="subtle" color="gray" ref={setActivatorNodeRef} aria-label={t('review.blocks.dragLabel', { label })} {...attributes} {...listeners}>
          <IconGripVertical aria-hidden="true" />
        </ActionIcon>
        <Button
          variant="default"
          size="compact-md"
          ref={setButtonRef(id, 'up')}
          disabled={isFirst}
          aria-label={t('review.blocks.moveUp')}
          onClick={() => onMove(index, index - 1, ['up', 'down'])}
        >
          {t('review.blocks.moveUp')}
        </Button>
        <Button
          variant="default"
          size="compact-md"
          ref={setButtonRef(id, 'down')}
          disabled={isLast}
          aria-label={t('review.blocks.moveDown')}
          onClick={() => onMove(index, index + 1, ['down', 'up'])}
        >
          {t('review.blocks.moveDown')}
        </Button>
        <Menu>
          <Menu.Target>
            <Button variant="default" size="compact-md" aria-label={t('review.blocks.moveTo')}>
              {t('review.blocks.moveTo')}
            </Button>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item disabled={isFirst} onClick={() => onMove(index, 0, ['up', 'down'])}>
              {t('review.blocks.moveToTop')}
            </Menu.Item>
            <Menu.Item disabled={isLast} onClick={() => onMove(index, total - 1, ['down', 'up'])}>
              {t('review.blocks.moveToBottom')}
            </Menu.Item>
          </Menu.Dropdown>
        </Menu>
        <Button variant="default" size="compact-md" aria-label={t('review.blocks.deleteBlock')} onClick={onDelete}>
          {t('review.blocks.deleteBlock')}
        </Button>
      </Group>
      <Box miw={0}>{children}</Box>
    </Stack>
  );
}
