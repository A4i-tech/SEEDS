import { useQuery } from '@tanstack/react-query';
import { useAuthStore } from '@features/auth/store/useAuthStore';
import { toApiState } from '@shared/utils/apiState';
import { getCoAdmins } from '../api/coAdmins';
import { registrationKeys } from '../types/registration.types';

export function useCoAdmins() {
  const status = useAuthStore((s) => s.status);
  const query = useQuery({
    queryKey: registrationKeys.coAdmins,
    queryFn: getCoAdmins,
    enabled: status === 'authenticated',
  });
  const state = toApiState(query);
  return { state, coAdmins: state.status === 'done' ? state.data : [], reload: () => void query.refetch() };
}
