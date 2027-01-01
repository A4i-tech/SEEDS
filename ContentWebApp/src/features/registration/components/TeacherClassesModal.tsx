import { Anchor, Button, Group, Loader, Modal, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { LoadError } from '@shared/components/LoadError';
import { combineStates } from '@shared/utils/apiState';
import { ClassFormModal } from './ClassFormModal';
import { useStudents } from '../hooks/useStudents';
import { useTeacherClasses } from '../hooks/useTeacherClasses';
import type { SchoolTeacher, TeacherClass } from '../types/registration.types';

export function TeacherClassesModal({ teacher, onClose }: { teacher: SchoolTeacher; onClose: () => void }) {
  const { t } = useTranslation();
  const classes = useTeacherClasses(teacher.id);
  const students = useStudents();
  const state = combineStates({ classes: classes.state, students: students.state });
  const [form, setForm] = useState<{ item?: TeacherClass }>();

  if (form && state.status === 'done') {
    return (
      <ClassFormModal
        teacherId={teacher.id}
        item={form.item}
        students={state.data.students}
        onClose={() => setForm(undefined)}
      />
    );
  }

  return (
    <Modal opened onClose={onClose} title={t('registration.classesOf', { name: teacher.name })} centered>
      <Stack gap="md">
        {state.status === 'loading' && <Loader aria-label={t('a11y.loading')} />}
        {state.status === 'error' && (
          <LoadError
            error={state.error}
            onRetry={() => {
              classes.reload();
              students.reload();
            }}
          />
        )}
        {state.status === 'done' && (
          <>
            {state.data.classes.length === 0 && <Text>{t('registration.emptyClasses')}</Text>}
            {state.data.classes.map((item) => (
              <Group key={item.id} justify="space-between" wrap="nowrap">
                <Stack gap={0}>
                  <Text variant="rowTitle">{item.name}</Text>
                  <Text size="sm" c="dimmed">
                    {item.identity
                      ? t('registration.classSummary', { ...item.identity, section: item.section })
                      : t('registration.classSummaryIncomplete', { section: item.section })}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {t('registration.studentCount', { count: item.students.length })}
                  </Text>
                </Stack>
                <Anchor component="button" type="button" variant="rowAction" onClick={() => setForm({ item })}>
                  {t('registration.edit')}
                </Anchor>
              </Group>
            ))}
            <Button onClick={() => setForm({})}>{t('registration.addClass')}</Button>
          </>
        )}
      </Stack>
    </Modal>
  );
}
