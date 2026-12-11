import { useEffect } from "react";
import { Outlet } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { Navbar } from "@/components/layout/Navbar";
import { Sidebar } from "@/components/layout/Sidebar";
import { useAuthStore } from "@/stores/auth";
import { applyTheme, useThemeStore } from "@/stores/theme";

export function AppLayout() {
  const accessToken = useAuthStore((state) => state.accessToken);
  const setMe = useAuthStore((state) => state.setMe);
  const mode = useThemeStore((state) => state.mode);

  useEffect(() => {
    applyTheme(mode);
  }, [mode]);

  const { data } = useQuery({
    queryKey: ["auth", "me"],
    queryFn: api.auth.me,
    enabled: Boolean(accessToken),
    staleTime: 30_000,
  });

  useEffect(() => {
    if (data) setMe(data);
  }, [data, setMe]);

  return (
    <div className="flex h-screen gap-3 overflow-hidden p-3">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col gap-3 overflow-hidden">
        <Navbar />
        <main className="scrollbar-thin min-h-0 flex-1 overflow-y-auto rounded-2xl border bg-background p-6 shadow-sm">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
