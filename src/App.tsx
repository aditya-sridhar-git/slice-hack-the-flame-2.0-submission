import { useEffect } from "react";
import { Route, Routes, useLocation } from "react-router";
import { AppLayout } from "./components/AppLayout";
import { Assistant } from "./pages/Assistant";
import { AuthPage } from "./pages/AuthPage";
import { Components } from "./pages/Components";
import { Dashboard } from "./pages/Dashboard";
import { ItemDetail } from "./pages/ItemDetail";
import { Items } from "./pages/Items";
import { Landing } from "./pages/Landing";
import { NotFound } from "./pages/NotFound";
import { Settings } from "./pages/Settings";

export function App() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<AuthPage key="login" mode="login" />} />
      <Route path="/signup" element={<AuthPage key="signup" mode="signup" />} />
      <Route path="/components" element={<Components />} />
      <Route path="/app" element={<AppLayout />}>
        <Route index element={<Dashboard />} />
        <Route path="items" element={<Items />} />
        <Route path="items/:id" element={<ItemDetail />} />
        <Route path="assistant" element={<Assistant />} />
        <Route path="settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}
