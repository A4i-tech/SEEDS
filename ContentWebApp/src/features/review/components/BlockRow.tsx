import { Box, Button, Group, Menu, Stack } from '@mantine/core';
import type { KeyboardEvent, ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import type { ReorderAction } from '@shared/hooks/useReorder';
import { useSortableRow } from '@shared/hooks/useSortableRow';
import classes from './BlockRow.module.css';

interface BlockRowProps {
  id: string;
  index: number;
  total: number;
  label: string;
  onMove: (from: number, to: number, focus: ReorderAction[]) => void;
  onDelete: () => void;
  onFocus: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
  setButtonRef: (id: string, action: ReorderAction) => (el: HTMLButtonElement | null) => void;
  children: ReactNode;
}

export function BlockRow({ id, index, total, label, onMove, onDelete, onFocus, onKeyDown, setButtonRef, children }: BlockRowProps) {
  const { t } = useTranslation();
  const { rowProps, handle } = useSortableRow(id, t('review.blocks.dragLabel', { label }));
  const isFirst = index === 0;
  const isLast = index === total - 1;
  return (
    <Stack gap="sm" className={classes.item} onFocusCapture={onFocus} onKeyDown={onKeyDown} {...rowProps}>
      <Group gap="xs" wrap="wrap" align="center">
        {handle}
        <Button
          variant="default"
          size="compact-md"
          ref={setButtonRef(id, 'up')}
          disabled={isFirst}
          onClick={() => onMove(index, index - 1, ['up', 'down'])}
        >
          {t('review.blocks.moveUp')}
        </Button>
        <Button
          variant="default"
          size="compact-md"
          ref={setButtonRef(id, 'down')}
          disabled={isLast}
          onClick={() => onMove(index, index + 1, ['down', 'up'])}
        >
          {t('review.blocks.moveDown')}
        </Button>
        <Menu>
          <Menu.Target>
            <Button variant="default" size="compact-md">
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
        <Button variant="default" size="compact-md" onClick={onDelete}>
          {t('review.blocks.deleteBlock')}
        </Button>
      </Group>
      <Box miw={0}>{children}</Box>
    </Stack>
  );
}
