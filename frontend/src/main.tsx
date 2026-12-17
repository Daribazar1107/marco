import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";

// Two pages in one app: /admin is the admin panel, everything else is the chat.
// Each one loads only its own code and CSS.
const App = lazy(() => import("./App"));
const AdminPage = lazy(() => import("./admin/AdminPage"));

const isAdmin = window.location.pathname.startsWith("/admin");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Suspense fallback={null}>{isAdmin ? <AdminPage /> : <App />}</Suspense>
  </StrictMode>,
);
