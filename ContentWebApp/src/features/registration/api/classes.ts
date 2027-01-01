import { z } from 'zod';
import { apiClient } from '@shared/services/apiClient';
import { teacherClassSchema, type TeacherClass, type TeacherClassSave } from '../types/registration.types';

const classesPath = (teacherId: string) => `/teacher/${encodeURIComponent(teacherId)}/classes`;

export async function getTeacherClasses(teacherId: string): Promise<TeacherClass[]> {
  const { data } = await apiClient.get(classesPath(teacherId));
  return z.array(teacherClassSchema).parse(data);
}

export async function saveTeacherClass(
  teacherId: string,
  { name, grade, section, subject, board, medium, ...body }: TeacherClassSave,
): Promise<TeacherClass> {
  const { data } = await apiClient.post(classesPath(teacherId), {
    ...body,
    name: name.trim(),
    section: section || undefined,
    identity: grade ? { grade: Number(grade), subject, board, medium } : null,
  });
  return teacherClassSchema.parse(data);
}
