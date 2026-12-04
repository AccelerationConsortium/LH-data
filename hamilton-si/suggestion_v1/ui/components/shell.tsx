"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { cx } from "@/components/ui-kit";

const NAV_ITEMS = [
  { href: "/campaigns", label: "Campaigns", note: "All active runs" },
  { href: "/campaigns/new", label: "New Campaign", note: "Configure & launch" },
  { href: "/deck", label: "Deck", note: "Inventory & controls" },
  { href: "/resources/devices", label: "Devices", note: "Instruments" },
  { href: "/resources/liquids", label: "Liquids", note: "Materials" },
  { href: "/resources/analysis-profiles", label: "Analysis", note: "Result pipelines" },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="app-shell">
      <aside className="app-rail">
        <Link href="/campaigns" className="brand-mark">
          <span className="brand-mark__dot" />
          <div>
            <p className="eyebrow">Liquid Handler</p>
            <strong>Optimizer</strong>
          </div>
        </Link>
        <nav className="main-nav" aria-label="Primary">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link key={item.href} href={item.href} className={cx("main-nav__item", active && "is-active")}>
                <span>{item.label}</span>
                <small>{item.note}</small>
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="app-frame">
        <header className="app-toolbar">
          <div>
            <p className="eyebrow">Bayesian Optimization Platform</p>
            <h1>Pipette calibration for liquid handlers.</h1>
          </div>
          <ThemeToggle />
        </header>
        <main className="app-main">{children}</main>
      </div>
    </div>
  );
}
