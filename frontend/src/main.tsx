import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "./theme";
import App from "./App";
import { Toaster } from "@/components/ui/sonner";
import { useTheme } from "./theme";
import "./styles.css";
import "./extra.css";
import "./theme-light.css";
import "./palette.css";

function ThemedToaster() {
  const [theme] = useTheme();
  return <Toaster position="bottom-right" theme={theme} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
    <ThemedToaster />
  </StrictMode>,
);
