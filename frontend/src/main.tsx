import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "@/app/App";
import { useAppStore } from "@/stores/authStore";
import "@/styles/index.css";

const savedTheme = useAppStore.getState().theme;
document.documentElement.classList.toggle("dark", savedTheme === "dark");

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
