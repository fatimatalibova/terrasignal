import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { WorkspaceProvider, useWorkspace } from "./context/WorkspaceContext";
import { AdaptationPlannerPage } from "./pages/AdaptationPlannerPage";
import { AiPredictionLabPage } from "./pages/AiPredictionLabPage";
import { DataMethodologyPage } from "./pages/DataMethodologyPage";
import { EnvironmentalExplorerPage } from "./pages/EnvironmentalExplorerPage";
import { ExecutiveOverviewPage } from "./pages/ExecutiveOverviewPage";
import { HeatVulnerabilityPage } from "./pages/HeatVulnerabilityPage";
import { InteractiveRiskMapPage } from "./pages/InteractiveRiskMapPage";
import { LoginPage } from "./pages/LoginPage";
import { ReportsExportsPage } from "./pages/ReportsExportsPage";
import { SettingsWorkspacePage } from "./pages/SettingsWorkspacePage";

function AuthenticatedApp() {
  const { user, loading } = useWorkspace();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-navy-950 text-sm text-slate-400">
        Initializing TerraSignal Geospatial Intelligence...
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<ExecutiveOverviewPage />} />
        <Route path="/map" element={<InteractiveRiskMapPage />} />
        <Route path="/explorer" element={<EnvironmentalExplorerPage />} />
        <Route path="/vulnerability" element={<HeatVulnerabilityPage />} />
        <Route path="/ml-lab" element={<AiPredictionLabPage />} />
        <Route path="/adaptation" element={<AdaptationPlannerPage />} />
        <Route path="/reports" element={<ReportsExportsPage />} />
        <Route path="/methodology" element={<DataMethodologyPage />} />
        <Route path="/settings" element={<SettingsWorkspacePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <WorkspaceProvider>
        <AuthenticatedApp />
      </WorkspaceProvider>
    </BrowserRouter>
  );
}
