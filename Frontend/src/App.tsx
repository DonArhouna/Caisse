import { useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { bootstrapSession } from "@/api/client";
import { AppLayout } from "@/components/layout/AppLayout";
import { RequireAuth, RequirePermission, SessionLoader } from "@/components/layout/guards";
import { CategoriesPage } from "@/pages/CategoriesPage";
import { CustomerDetailPage } from "@/pages/CustomerDetailPage";
import { CustomersPage } from "@/pages/CustomersPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { LoginPage } from "@/pages/LoginPage";
import { ProductsPage } from "@/pages/ProductsPage";
import { PurchaseOrdersPage } from "@/pages/PurchaseOrdersPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { RolesPage } from "@/pages/RolesPage";
import { AgingPage } from "@/pages/AgingPage";
import { StockPage } from "@/pages/StockPage";
import { SupplierDetailPage } from "@/pages/SupplierDetailPage";
import { SuppliersPage } from "@/pages/SuppliersPage";
import { UsersPage } from "@/pages/UsersPage";
import { useAuthStore } from "@/stores/auth";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function PlaceholderPage({ title }: { title: string }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="max-w-sm text-sm text-muted-foreground">Ce module sera livré dans une phase ultérieure.</p>
    </div>
  );
}

/**
 * Restaure la session au démarrage : le refresh token est un cookie HttpOnly,
 * l'access token est conservé uniquement en mémoire.
 */
function SessionBootstrap({ children }: { children: React.ReactNode }) {
  const status = useAuthStore((state) => state.status);

  useEffect(() => {
    void bootstrapSession();
  }, []);

  if (status === "loading") return <SessionLoader />;
  return <>{children}</>;
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <SessionBootstrap>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              element={
                <RequireAuth>
                  <AppLayout />
                </RequireAuth>
              }
            >
              <Route index element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/profil" element={<ProfilePage />} />
              <Route
                path="/utilisateurs"
                element={
                  <RequirePermission permission="users:view">
                    <UsersPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/roles"
                element={
                  <RequirePermission permission="roles:view">
                    <RolesPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/categories"
                element={
                  <RequirePermission permission="categories:view">
                    <CategoriesPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/articles"
                element={
                  <RequirePermission permission="products:view">
                    <ProductsPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/stock"
                element={
                  <RequirePermission permission="stock:view">
                    <StockPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/fournisseurs"
                element={
                  <RequirePermission permission="suppliers:view">
                    <SuppliersPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/fournisseurs/balance-agee"
                element={
                  <RequirePermission permission="purchases:view">
                    <AgingPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/fournisseurs/:id"
                element={
                  <RequirePermission permission="suppliers:view">
                    <SupplierDetailPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/achats"
                element={
                  <RequirePermission permission="purchases:view">
                    <PurchaseOrdersPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/clients"
                element={
                  <RequirePermission permission="customers:view">
                    <CustomersPage />
                  </RequirePermission>
                }
              />
              <Route
                path="/clients/:id"
                element={
                  <RequirePermission permission="customers:view">
                    <CustomerDetailPage />
                  </RequirePermission>
                }
              />
              <Route path="/ventes" element={<PlaceholderPage title="Ventes" />} />
              <Route path="/caisse" element={<PlaceholderPage title="Caisse" />} />
              <Route path="/parametres" element={<PlaceholderPage title="Paramètres" />} />
              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Route>
          </Routes>
        </SessionBootstrap>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
