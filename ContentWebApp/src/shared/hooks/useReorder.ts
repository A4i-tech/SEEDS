import { KeyboardSensor, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { sortableKeyboardCoordinates } from '@dnd-kit/sortable';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';

export type ReorderAction = 'up' | 'down' | 'remove';

const NO_FOCUS = { id: '', actions: [] as ReorderAction[] };

export function useReorder<T extends { id: string }>(
  items: T[],
  onChange: (items: T[]) => void,
  announce: (item: T, position: number, total: number) => string,
) {
  const [announcement, setAnnouncement] = useState('');
  const buttonRefs = useRef<Record<string, HTMLButtonElement>>({});
  const pendingFocus = useRef(NO_FOCUS);
  const total = items.length;
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  useEffect(() => {
    const { id, actions } = pendingFocus.current;
    pendingFocus.current = NO_FOCUS;
    if (actions.length === 0) return;
    actions
      .map((action) => buttonRefs.current[`${id}:${action}`])
      .filter((button) => !button.disabled)[0]
      .focus();
  }, [items]);

  const focusAfter = (id: string, actions: ReorderAction[]) => {
    pendingFocus.current = { id, actions };
  };

  const move = (from: number, to: number, focus: ReorderAction[]) => {
    if (to < 0 || to >= total) return;
    const next = [...items];
    const [item] = next.splice(from, 1);
    next.splice(to, 0, item);
    focusAfter(item.id, focus);
    setAnnouncement(announce(item, to + 1, total));
    onChange(next);
  };

  const handleDragEnd = ({ active, over }: DragEndEvent) => {
    if (over && active.id !== over.id) {
      move(
        items.findIndex((item) => item.id === active.id),
        items.findIndex((item) => item.id === over.id),
        [],
      );
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLElement>, index: number) => {
    if (!event.altKey || (event.key !== 'ArrowUp' && event.key !== 'ArrowDown')) return;
    event.preventDefault();
    if (event.key === 'ArrowUp') move(index, index - 1, ['up', 'down']);
    else move(index, index + 1, ['down', 'up']);
  };

  const setButtonRef = (id: string, action: ReorderAction) => (element: HTMLButtonElement | null) => {
    if (element) buttonRefs.current[`${id}:${action}`] = element;
  };

  return { announcement, setAnnouncement, move, focusAfter, handleKeyDown, handleDragEnd, setButtonRef, sensors };
}
