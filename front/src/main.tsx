import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App";
import "./styles/tokens.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 10,
      retry: 1,
    },
  },
});

// This separate page observes the same browser session without initializing or
// resetting it. It is deliberately not available in the production build.
const DemoTrace = import.meta.env.DEV && window.location.pathname === "/demo/trace"
  ? React.lazy(() => import("./demo/DemoTracePage").then(m => ({ default: m.DemoTracePage })))
  : null;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      {DemoTrace ? <React.Suspense fallback={null}><DemoTrace /></React.Suspense> : <App />}
    </QueryClientProvider>
  </React.StrictMode>,
);
