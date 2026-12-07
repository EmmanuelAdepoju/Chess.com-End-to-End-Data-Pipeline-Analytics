import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/space-grotesk/500.css";
import "@fontsource/space-grotesk/700.css";
import "./styles.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Privacy } from "./screens/Privacy";

// One real path besides the app itself; Hosting serves index.html for every path.
const isPrivacy = window.location.pathname.replace(/\/+$/, "") === "/privacy";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {isPrivacy ? <Privacy /> : <App />}
  </StrictMode>,
);
