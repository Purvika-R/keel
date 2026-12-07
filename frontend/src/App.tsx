import React, { lazy, Suspense, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { Layout } from "./components/Layout";
import { LoginPage } from "./pages/LoginPage";


const ExecutiveDesk = lazy(() => import("./pages/ExecutiveDesk").then((m) => ({ default: m.ExecutiveDesk })));
const InvoicesPage = lazy(() => import("./pages/InvoicesPage").then((m) => ({ default: m.InvoicesPage })));
const InvoiceDetailPage = lazy(() => import("./pages/InvoiceDetailPage").then((m) => ({ default: m.InvoiceDetailPage })));
const ApprovalsPage = lazy(() => import("./pages/ApprovalsPage").then((m) => ({ default: m.ApprovalsPage })));
const PaymentsPage = lazy(() => import("./pages/PaymentsPage").then((m) => ({ default: m.PaymentsPage })));
const VendorsPage = lazy(() => import("./pages/MasterDataPages").then((m) => ({ default: m.VendorsPage })));
const PurchaseOrdersPage = lazy(() => import("./pages/MasterDataPages").then((m) => ({ default: m.PurchaseOrdersPage })));
const GovernancePage = lazy(() => import("./pages/GovernancePage").then((m) => ({ default: m.GovernancePage })));

function ProtectedRoutes() {
  const { user, loading } = useAuth();
  const [refreshSignal, setRefreshSignal] = useState(0);

  if (loading) {
    return (
      <div className="min-h-screen bg-canvas flex items-center justify-center font-mono text-xs text-muted">
        Initializing Keel AP...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return (
    <Suspense fallback={<div className="min-h-screen bg-canvas flex items-center justify-center font-mono text-xs text-muted">Loading Keel AP workspace...</div>}>
      <Routes>
        <Route element={<Layout onGlobalRefresh={() => setRefreshSignal((s) => s + 1)} />}>
          <Route path="/" element={<ExecutiveDesk refreshSignal={refreshSignal} />} />
          <Route path="/invoices" element={<InvoicesPage refreshSignal={refreshSignal} />} />
          <Route path="/invoices/:id" element={<InvoiceDetailPage />} />
          <Route path="/approvals" element={<ApprovalsPage refreshSignal={refreshSignal} />} />
          <Route path="/payments" element={<PaymentsPage refreshSignal={refreshSignal} />} />
          <Route path="/vendors" element={<VendorsPage />} />
          <Route path="/purchase-orders" element={<PurchaseOrdersPage />} />
          <Route path="/governance" element={<GovernancePage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/*" element={<ProtectedRoutes />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
