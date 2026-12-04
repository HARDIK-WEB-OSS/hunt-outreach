import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import { Toaster } from "@/components/ui/sonner";
import "./styles.css";
import "./extra.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
    <Toaster position="bottom-right" theme="dark" />
  </StrictMode>,
);
