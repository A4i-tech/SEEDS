import { MultiSelect, Select, TextInput } from '@mantine/core';
import { useForm } from '@mantine/form';
import { useTranslation } from 'react-i18next';
import { zodValidate } from '@shared/utils/schema';
import { selectValue } from '@shared/utils/select';
import { FormModal } from './FormModal';
import { useTeacherClasses } from '../hooks/useTeacherClasses';
import { classFormSchema, type ClassForm, type Student, type TeacherClass } from '../types/registration.types';

const GRADES = Array.from({ length: 12 }, (_, i) => String(i + 1));
const TEXT_FIELDS = ['subject', 'board', 'medium'] as const;
const EMPTY_VALUES: ClassForm = {
  name: '',
  grade: '',
  section: '',
  subject: '',
  board: '',
  medium: '',
  students: [],
};

function initialValues(item?: TeacherClass): ClassForm {
  if (!item) return EMPTY_VALUES;
  const { grade = '', subject = '', board = '', medium = '' } = item.identity ?? {};
  return {
    name: item.name,
    grade: String(grade),
    section: item.section,
    subject,
    board,
    medium,
    students: item.students,
  };
}

export function ClassFormModal({
  teacherId,
  item,
  students,
  onClose,
}: {
  teacherId: string;
  item?: TeacherClass;
  students: Student[];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const { save } = useTeacherClasses(teacherId);
  const form = useForm<ClassForm>({
    initialValues: initialValues(item),
    validate: zodValidate(classFormSchema),
  });

  return (
    <FormModal
      title={t(item ? 'registration.editClass' : 'registration.addClass')}
      submitLabel={t('registration.save')}
      errorMessage={save.error && save.error.message}
      isPending={save.isPending}
      onClose={onClose}
      onSubmit={form.onSubmit((values) => save.mutate({ ...values, id: item?.id }, { onSuccess: onClose }))}
    >
      <TextInput label={t('registration.className')} required {...form.getInputProps('name')} />
      <Select
        label={t('registration.grade')}
        data={GRADES}
        clearable
        {...form.getInputProps('grade')}
        onChange={(value) => form.setFieldValue('grade', selectValue(value))}
      />
      <TextInput
        label={t('registration.section')}
        required={!!item}
        description={!item && t('registration.sectionHint')}
        maxLength={3}
        {...form.getInputProps('section')}
        onChange={(event) =>
          form.setFieldValue('section', event.currentTarget.value.toUpperCase().replace(/[^A-Z0-9]/g, ''))
        }
      />
      {TEXT_FIELDS.map((field) => (
        <TextInput key={field} label={t(`registration.${field}`)} {...form.getInputProps(field)} />
      ))}
      <MultiSelect
        label={t('registration.tabs.students')}
        withAsterisk
        searchable
        nothingFoundMessage={t('common.nothingFound')}
        data={students.map((student) => ({
          value: student.id,
          label: t('registration.studentOption', { name: student.name, phone: student.phone_number }),
        }))}
        {...form.getInputProps('students')}
      />
    </FormModal>
  );
}
