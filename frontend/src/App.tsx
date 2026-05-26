import { Navigate, Outlet, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { useWebSocket } from "@/hooks/useWebSocket";
import { ParamSearchView } from "@/routes/ParamSearchView";
import { RecommendView } from "@/routes/RecommendView";
import { SettingsView } from "@/routes/SettingsView";
import { SimulationView } from "@/routes/SimulationView";
import { WindowAView } from "@/routes/WindowAView";
import { WindowBView } from "@/routes/WindowBView";

export default function App() {
  useWebSocket();
  return (
    <Routes>
      <Route element={<ShellLayout />}>
        <Route path="/" element={<Navigate to="/live" replace />} />
        <Route path="/live" element={<WindowBView />} />
        <Route path="/recommend" element={<RecommendView />} />
        <Route path="/simulation" element={<SimulationView />} />
        <Route path="/demo" element={<WindowAView />} />
        <Route path="/optimize" element={<ParamSearchView />} />
        <Route path="/settings" element={<SettingsView />} />
        {/* Legacy paths — keep redirects so bookmarks/history don't 404. */}
        <Route path="/window/a" element={<Navigate to="/demo" replace />} />
        <Route path="/window/b" element={<Navigate to="/live" replace />} />
        <Route path="/sim" element={<Navigate to="/simulation" replace />} />
        <Route path="/params" element={<Navigate to="/optimize" replace />} />
        <Route path="*" element={<Navigate to="/live" replace />} />
      </Route>
    </Routes>
  );
}

function ShellLayout() {
  return (
    <AppShell>
      <Outlet />
    </AppShell>
  );
}
