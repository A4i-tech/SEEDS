import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { ActionIcon } from '@mantine/core';
import { IconGripVertical } from '@tabler/icons-react';

export function useSortableRow(id: string, handleLabel: string) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging, isOver } = useSortable({ id });
  const rowProps = {
    ref: setNodeRef,
    style: { transform: CSS.Transform.toString(transform), transition },
    'data-dragging': isDragging,
    'data-drop-target': isOver && !isDragging,
  };
  const handle = (
    <ActionIcon variant="subtle" color="gray" ref={setActivatorNodeRef} aria-label={handleLabel} {...attributes} {...listeners}>
      <IconGripVertical aria-hidden="true" />
    </ActionIcon>
  );
  return { rowProps, handle };
}
