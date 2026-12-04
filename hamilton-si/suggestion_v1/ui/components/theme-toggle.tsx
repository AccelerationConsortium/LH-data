"use client";

import { useEffect, useState } from "react";

type ThemeMode = "light" | "dark";

function resolveTheme(): ThemeMode {
  if (typeof document === "undefined") {
    return "dark";
  }
  return (document.documentElement.dataset.theme as ThemeMode | undefined) ?? "dark";
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<ThemeMode>("dark");

  useEffect(() => {
    setTheme(resolveTheme());
  }, []);

  const nextTheme: ThemeMode = theme === "dark" ? "light" : "dark";

  return (
    <button
      className="theme-toggle"
      onClick={() => {
        const updated = nextTheme;
        document.documentElement.dataset.theme = updated;
        window.localStorage.setItem("suggestion-theme", updated);
        setTheme(updated);
      }}
      type="button"
    >
      <span className="theme-toggle__glyph" aria-hidden="true">
        {theme === "dark" ? "◐" : "◑"}
      </span>
      <span>{theme === "dark" ? "Dark Lab" : "Light Lab"}</span>
    </button>
  );
}
