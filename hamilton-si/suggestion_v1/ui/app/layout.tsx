import type { Metadata } from "next";
import { ReactNode } from "react";

import { Shell } from "@/components/shell";

import "./globals.css";

const themeBootScript = `
(() => {
  const stored = window.localStorage.getItem("suggestion-theme");
  const preferred = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = stored || preferred;
})();
`;

export const metadata: Metadata = {
  title: "LH Optimizer",
  description: "Bayesian optimization platform for liquid handler pipette calibration.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body suppressHydrationWarning>
        <script dangerouslySetInnerHTML={{ __html: themeBootScript }} />
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
