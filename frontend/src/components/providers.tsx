"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ToastProvider } from "./ui";

export type Theme = "system" | "light" | "dark";
const ThemeCtx = createContext<{ theme: Theme; setTheme: (t: Theme) => void }>({ theme: "system", setTheme: () => {} });
export const useTheme = () => useContext(ThemeCtx);

function apply(t: Theme) {
  const dark = t === "dark" || (t === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [theme, set] = useState<Theme>("system");
  useEffect(() => {
    let t: Theme = "system";
    try { t = (localStorage.getItem("jobbr-theme") as Theme) || "system"; } catch {}
    set(t);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => { try { apply((localStorage.getItem("jobbr-theme") as Theme) || "system"); } catch { apply("system"); } };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  const setTheme = useCallback((t: Theme) => {
    set(t);
    try { localStorage.setItem("jobbr-theme", t); } catch {}
    apply(t);
  }, []);
  return <ThemeCtx.Provider value={{ theme, setTheme }}><ToastProvider>{children}</ToastProvider></ThemeCtx.Provider>;
}
