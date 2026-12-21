import { z } from 'zod';
import { list, text } from '@shared/utils/schema';

export const schoolCreateSchema = z.object({
  name: z.string(),
  email: z.string(),
  password: z.string(),
});

export type SchoolCreate = z.infer<typeof schoolCreateSchema>;

export const schoolUpdateSchema = z.object({
  name: z.string(),
  email: z.string(),
  password: z.string(),
});

export type SchoolUpdate = z.infer<typeof schoolUpdateSchema>;

export const schoolSchema = z.object({
  id: z.string(),
  tenant_id: text,
  name: z.string(),
  email: text,
  is_active: z.boolean(),
  created_at: text,
  updated_at: text,
});

export type School = z.infer<typeof schoolSchema>;

export const schoolTeacherSchema = z.object({
  id: z.string(),
  name: z.string(),
  phone_number: text,
  role: z.enum(['teacher', 'content_creator']),
  board: text,
  grades: list(z.number()),
  subjects: list(z.string()),
});

export type SchoolTeacher = z.infer<typeof schoolTeacherSchema>;

const phoneNumber = z.string().refine((v) => /^\d{10}$/.test(v), 'Enter a valid 10-digit phone number');

const classAssignment = {
  board: z.string(),
  grades: z.array(z.coerce.number()),
  subjects: z.array(z.string()),
};

const gradesWithSubjects = (v: { grades: number[]; subjects: string[] }) =>
  (v.grades.length > 0) === (v.subjects.length > 0);
const gradesWithSubjectsIssue = { path: ['subjects'], message: 'registration.errors.gradesNeedSubjects' };

export const teacherRegisterSchema = z
  .object({
    phone_number: phoneNumber,
    password: z.string(),
    name: z.string(),
    role: z.string().default('teacher'),
    ...classAssignment,
  })
  .refine(gradesWithSubjects, gradesWithSubjectsIssue);

export type TeacherRegister = z.infer<typeof teacherRegisterSchema>;

export const volunteerRegisterSchema = z.object({
  name: z.string().trim().min(1, 'registration.errors.nameRequired'),
  email: z.email('registration.errors.emailInvalid'),
  password: z.string().min(8, 'registration.errors.passwordShort'),
});

export type VolunteerRegister = z.infer<typeof volunteerRegisterSchema>;

export const volunteerSchema = z.object({ id: z.string(), name: z.string(), email: text });

export type Volunteer = z.infer<typeof volunteerSchema>;

export const coAdminSchema = z.object({ id: z.string(), name: z.string(), email: text });

export type CoAdmin = z.infer<typeof coAdminSchema>;

export const teacherUpdateSchema = z
  .object({
    name: z.string(),
    phone_number: phoneNumber,
    password: z.string(),
    ...classAssignment,
  })
  .refine(gradesWithSubjects, gradesWithSubjectsIssue);

export type TeacherUpdate = z.infer<typeof teacherUpdateSchema>;

 const teacherTransferSchema = z.object({
  teacher_id: z.string(),
  target_school_id: z.string(),
});

export type TeacherTransfer = z.infer<typeof teacherTransferSchema>;

export const teacherSchema = z.object({
  id: z.string(),
  role: text,
  name: z.string(),
  email: text,
  phone_number: text,
  tenant_id: text,
  school_id: text,
  tenant_name: text,
  is_active: z.boolean(),
  created_at: text,
  updated_at: text,
});

export type Teacher = z.infer<typeof teacherSchema>;

export const studentCreateSchema = z.object({
  name: z.string(),
  phone_number: phoneNumber,
});

export type StudentCreate = z.infer<typeof studentCreateSchema>;

export const studentUpdateSchema = z.object({
  name: z.string(),
  phone_number: phoneNumber,
});

export type StudentUpdate = z.infer<typeof studentUpdateSchema>;

export const studentSchema = z.object({
  id: z.string(),
  name: z.string(),
  phone_number: text,
  school_id: text,
});

export type Student = z.infer<typeof studentSchema>;

export const registrationKeys = {
  all: ['registration'] as const,
  students: ['registration', 'students'] as const,
  teachers: ['registration', 'teachers'] as const,
  schools: ['registration', 'schools'] as const,
  volunteers: ['registration', 'volunteers'] as const,
  coAdmins: ['registration', 'coAdmins'] as const,
};
