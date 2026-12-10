import { beforeEach, describe, expect, it, vi } from 'vitest';

import { apiClient } from '@shared/services/apiClient';
import { getCoAdmins, registerCoAdmin } from '../../../../../src/features/registration/api/coAdmins';

vi.mock('@shared/services/apiClient', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }));

describe('coAdmins api', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('getCoAdmins reads /tenant/co-admins', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ data: [{ id: 'c1', name: 'A', email: 'a@x.com' }] });
    const result = await getCoAdmins();
    expect(apiClient.get).toHaveBeenCalledWith('/tenant/co-admins');
    expect(result).toEqual([{ id: 'c1', name: 'A', email: 'a@x.com' }]);
  });

  it('registerCoAdmin posts to /tenant/co-admins', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: {} });
    await registerCoAdmin({ name: 'A', email: 'a@x.com', password: 'longenough1' });
    expect(apiClient.post).toHaveBeenCalledWith('/tenant/co-admins', { name: 'A', email: 'a@x.com', password: 'longenough1' });
  });
});
