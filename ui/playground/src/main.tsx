import "@xyflow/react/dist/style.css";
// The site's tokens, buttons and fields, shared rather than copied. The rest is this folder's.
import "../../assets/tokens.css";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
