import { MultiSelect, PasswordInput, Select, TagsInput, TextInput } from '@mantine/core';
import { useForm } from '@mantine/form';
import { zodValidate } from '@shared/utils/schema';
import { useTranslation } from 'react-i18next';
import { FormModal } from './FormModal';
import { useTeachers } from '../hooks/useTeachers';
import {
  teacherRegisterSchema,
  teacherUpdateSchema,
  type SchoolTeacher,
} from '../types/registration.types';

 type TeacherFormValues = {
  name: string;
  phone_number: string;
  password: string;
  role: string;
  board: string;
  grades: string[];
  subjects: string[];
};

export const EMPTY_VALUES: TeacherFormValues = {
  name: '', phone_number: '', password: '', role: 'teacher', board: '', grades: [], subjects: [],
};

type TeacherSubmitValues = Omit<TeacherFormValues, 'grades'> & { grades: number[] };

const GRADE_OPTIONS = Array.from({ length: 12 }, (_, i) => String(i + 1));

export const MODE_CONFIG = {
  create: {
    title: 'registration.addTeacher',
    passwordLabel: 'registration.password',
    passwordRequired: true,
    showRole: true,
    schema: teacherRegisterSchema,
  },
  edit: {
    title: 'registration.editTeacher',
    passwordLabel: 'registration.newPassword',
    passwordRequired: false,
    showRole: false,
    schema: teacherUpdateSchema,
  },
};

export function TeacherFormModal({ teacher, onClose }: { teacher?: SchoolTeacher; onClose: () => void }) {
  const { t } = useTranslation();
  const { register, update } = useTeachers();
  const config = MODE_CONFIG[teacher ? 'edit' : 'create'];
  const mutation = teacher ? update : register;
  const form = useForm<TeacherFormValues, TeacherSubmitValues>({
    initialValues: teacher
      ? {
          ...EMPTY_VALUES,
          name: teacher.name,
          phone_number: teacher.phone_number,
          board: teacher.board,
          grades: teacher.grades.map(String),
          subjects: teacher.subjects,
        }
      : EMPTY_VALUES,
    transformValues: (v) => ({ ...v, grades: v.grades.map(Number) }),
    validate: zodValidate(config.schema),
  });

  const handleSubmit = (values: TeacherSubmitValues) => {
    const options = { onSuccess: onClose };
    if (teacher) {
      update.mutate(
        {
          id: teacher.id,
          body: {
            name: values.name,
            phone_number: values.phone_number,
            password: values.password,
            board: values.board,
            grades: values.grades,
            subjects: values.subjects,
          },
        },
        options,
      );
    } else {
      register.mutate(values, options);
    }
  };

  return (
    <FormModal
      title={t(config.title)}
      submitLabel={t('registration.save')}
      errorMessage={mutation.error && mutation.error.message}
      isPending={mutation.isPending}
      onClose={onClose}
      onSubmit={form.onSubmit(handleSubmit)}
    >
      <TextInput label={t('registration.name')} required {...form.getInputProps('name')} />
      <TextInput label={t('registration.phone')} required {...form.getInputProps('phone_number')} />
      <PasswordInput
        label={t(config.passwordLabel)}
        required={config.passwordRequired}
        {...form.getInputProps('password')}
      />
      <TextInput label={t('registration.board')} placeholder="CBSE" {...form.getInputProps('board')} />
      <MultiSelect
        label={t('registration.grades')}
        data={GRADE_OPTIONS}
        {...form.getInputProps('grades')}
      />
      <TagsInput
        label={t('registration.subjects')}
        description={t('registration.subjectsHint')}
        {...form.getInputProps('subjects')}
      />
      {config.showRole && (
        <Select
          label={t('registration.role')}
          data={[
            { value: 'teacher', label: t('registration.roles.teacher') },
            { value: 'content_creator', label: t('registration.roles.content_creator') },
          ]}
          {...form.getInputProps('role')}
        />
      )}
    </FormModal>
  );
}
