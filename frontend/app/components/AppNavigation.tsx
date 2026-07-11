"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const navItems = [
  { href: "/stock-analyzer", label: "Stock Analyzer" },
  { href: "/market-behaviour", label: "Market Behaviour" },
  { href: "/news", label: "Stock News" },
  { href: "/market-news", label: "Market News" }
];

export default function AppNavigation() {
  const pathname = usePathname();

  return (
    <header className="app-header">
      <nav className="app-nav" aria-label="Main menu">
        <Link className="brand-link" href="/stock-analyzer">
          TradingBox
        </Link>
        <div className="menu-links">
          {navItems.map((item) => {
            const isActive = pathname === item.href;

            return (
              <Link
                aria-current={isActive ? "page" : undefined}
                className={`menu-link${isActive ? " menu-link-active" : ""}`}
                href={item.href}
                key={item.href}
              >
                {item.label}
              </Link>
            );
          })}
        </div>
      </nav>
    </header>
  );
}
