import { useRole, useSchoolId } from '@features/auth/store/useAuthStore';
import { isTenantAdmin } from '@shared/utils/jwt';

export function useLibraryAccess() {
  const role = useRole();
  const schoolId = useSchoolId();
  const isTenant = isTenantAdmin(role);
  return {
    canDeleteCourse: isTenant,
    canModifyContent: (ownerSchoolId: string) => isTenant || ownerSchoolId === schoolId,
  };
}
