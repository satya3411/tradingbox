"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { useCredits } from "../context/CreditsContext";

type NavItem = {
  href: string;
  label: string;
};

const toolItems: NavItem[] = [
  { href: "/stock-analyzer", label: "Stock Analyzer" },
  { href: "/advanced-elliott", label: "Advanced Elliot" },
  { href: "/advanced-volatility", label: "Advanced Volatility" },
  { href: "/market-behaviour", label: "Market Behaviour" }
];

const demoTradingItems: NavItem[] = [
  { href: "/mock-trading", label: "Mock Trading" },
  { href: "/nifty-demo-tick", label: "Nifty Demo Tick" }
];

const newsItems: NavItem[] = [
  { href: "/market-news", label: "Market News" },
  { href: "/news", label: "Stock News" }
];

const profileItems: NavItem[] = [
  { href: "/profile", label: "Send Email" },
  { href: "/profile/credits", label: "Credits" },
  { href: "/profile/alerts", label: "Alert Settings" },
  { href: "/profile/broker", label: "Broker Settings" }
];

function isItemActive(pathname: string, item: NavItem) {
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function isGroupActive(pathname: string, items: NavItem[]) {
  return items.some((item) => isItemActive(pathname, item));
}

function NavDropdown({ label, items }: { label: string; items: NavItem[] }) {
  const pathname = usePathname() ?? "";
  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement | null>(null);
  const isActive = isGroupActive(pathname, items);

  useEffect(() => {
    setIsOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }

    function handlePointerDown(event: PointerEvent) {
      if (!dropdownRef.current?.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    }

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  return (
    <div className="nav-dropdown" ref={dropdownRef}>
      <button
        aria-expanded={isOpen}
        aria-haspopup="menu"
        className={`menu-link nav-dropdown-trigger${isActive ? " menu-link-active" : ""}`}
        onClick={() => setIsOpen((current) => !current)}
        type="button"
      >
        {label}
      </button>
      <div
        className={`nav-submenu${isOpen ? " nav-submenu-open" : ""}`}
        role="menu"
        aria-label={`${label} menu`}
      >
        {items.map((item) => {
          const itemActive = isItemActive(pathname, item);

          return (
            <Link
              aria-current={itemActive ? "page" : undefined}
              className={`nav-submenu-link${itemActive ? " nav-submenu-link-active" : ""}`}
              href={item.href}
              key={item.href}
              onClick={() => setIsOpen(false)}
              role="menuitem"
            >
              {item.label}
            </Link>
          );
        })}
      </div>
    </div>
  );
}

export default function AppNavigation() {
  const pathname = usePathname() ?? "";
  const { creditsAvailable, isLoading, logout, role } = useCredits();

  return (
    <header className="app-header">
      <nav className="app-nav" aria-label="Main menu">
        <Link className="brand-link" href="/marketwatch">
          TradingBox
        </Link>
        <div className="menu-links">
          <Link
            aria-current={pathname === "/marketwatch" ? "page" : undefined}
            className={`menu-link${
              pathname === "/marketwatch" ? " menu-link-active" : ""
            }`}
            href="/marketwatch"
          >
            MarketWatch
          </Link>
          <NavDropdown label="Demo Trading" items={demoTradingItems} />
          <NavDropdown label="Tools" items={toolItems} />
          <NavDropdown label="News" items={newsItems} />

          {role === "guest" ? (
            <Link
              aria-current={pathname === "/login" ? "page" : undefined}
              className={`menu-link${
                pathname === "/login" ? " menu-link-active" : ""
              }`}
              href="/login"
            >
              Login
            </Link>
          ) : null}

          <NavDropdown label="Profile" items={profileItems} />

          {role === "user" ? (
            <button
              className="menu-link nav-logout-button"
              onClick={logout}
              type="button"
            >
              Logout
            </button>
          ) : null}

          <span className={`nav-credit-pill nav-credit-pill-${role}`}>
            <span>{role}</span>
            <strong>{isLoading ? "..." : creditsAvailable} credits</strong>
          </span>
        </div>
      </nav>
    </header>
  );
}