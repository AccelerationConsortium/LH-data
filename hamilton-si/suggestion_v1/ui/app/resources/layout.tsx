"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ReactNode } from "react";

const tabs = [
  { href: "/resources/devices", label: "Devices" },
  { href: "/resources/liquids", label: "Liquids" },
  { href: "/resources/analysis-profiles", label: "Analysis Profiles" },
];

export default function ResourcesLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="resource-layout">
      <div className="resource-layout__nav">
        <div>
          <p className="eyebrow">Resources</p>
          <h2>Core lab registry screens</h2>
        </div>
        <div className="resource-layout__tabs">
          {tabs.map((tab) => (
            <Link
              className={`resource-layout__tab ${pathname === tab.href || pathname.startsWith(`${tab.href}/`) ? "is-active" : ""}`}
              href={tab.href}
              key={tab.href}
            >
              {tab.label}
            </Link>
          ))}
        </div>
      </div>
      {children}
    </div>
  );
}
