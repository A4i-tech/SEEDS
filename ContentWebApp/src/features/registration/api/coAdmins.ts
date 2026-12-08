import { z } from 'zod';
import { apiClient } from '@shared/services/apiClient';
import { coAdminSchema, type CoAdmin, type VolunteerRegister } from '../types/registration.types';

export async function getCoAdmins(): Promise<CoAdmin[]> {
  const { data } = await apiClient.get('/tenant/co-admins');
  return z.array(coAdminSchema).parse(data);
}

export async function registerCoAdmin(body: VolunteerRegister): Promise<void> {
  await apiClient.post('/tenant/co-admins', body);
}
