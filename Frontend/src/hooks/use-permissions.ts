import { useAuthStore } from "@/stores/auth";

export function usePermissions() {
  const permissions = useAuthStore((state) => state.permissions);
  const user = useAuthStore((state) => state.user);

  const can = (permission: string | string[]) => {
    if (user?.is_superuser) return true;
    const required = Array.isArray(permission) ? permission : [permission];
    return required.every((code) => permissions.includes(code));
  };

  return { can, permissions, isSuperuser: Boolean(user?.is_superuser) };
}
