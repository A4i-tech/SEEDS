import { Group, Text } from '@mantine/core';
import { Children, Fragment, type ReactNode } from 'react';
import classes from './RowActions.module.css';

export function RowActions({ children }: { children: ReactNode }) {
  return (
    <Group gap="xs" wrap="nowrap" className={classes.root} style={{ whiteSpace: 'nowrap' }}>
      {Children.toArray(children).map((child, i) => (
        <Fragment key={i}>
          {i > 0 && (
            <Text span aria-hidden data-separator>
              ·
            </Text>
          )}
          {child}
        </Fragment>
      ))}
    </Group>
  );
}
