import { useMutation, useQuery } from '@tanstack/react-query';
import { toApiState } from '@shared/utils/apiState';
import { getTeacherClasses, saveTeacherClass } from '../api/classes';
import { registrationKeys, type TeacherClassSave } from '../types/registration.types';
import { useRegistrationRefresh } from './useRegistrationRefresh';

export function useTeacherClasses(teacherId: string) {
  const { saved } = useRegistrationRefresh();

  const classes = useQuery({
    queryKey: registrationKeys.classes(teacherId),
    queryFn: () => getTeacherClasses(teacherId),
  });

  const save = useMutation({
    mutationFn: (body: TeacherClassSave) => saveTeacherClass(teacherId, body),
    onSuccess: saved,
  });

  return {
    state: toApiState(classes),
    reload: () => void classes.refetch(),
    save,
  };
}
