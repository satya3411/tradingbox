"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useCredits } from "../context/CreditsContext";

const navItems = [
  { href: "/stock-analyzer", label: "Stock Analyzer" },
  { href: "/advanced-elliott", label: "Advanced Elliott" },
  { href: "/advanced-volatility", label: "Advanced Volatility" },
  { href: "/market-behaviour", label: "Market Behaviour" },
  { href: "/news", label: "Stock News" },
  { href: "/market-news", label: "Market News" }
];

const profileItems = [{ href: "/profile/credits", label: "Credits" }];

export default function AppNavigation() {
  const pathname = usePathname() ?? "";
  const { creditsAvailable, isLoading, logout, role } = useCredits();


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

          <div className="profile-menu">
            <Link
              className={`menu-link${
                pathname.startsWith("/profile") ? " menu-link-active" : ""
              }`}
              href="/profile"
            >
              Profile
            </Link>
            <div className="profile-submenu" aria-label="Profile menu">
              {profileItems.map((item) => {
                const isActive = pathname === item.href;

                return (
                  <Link
                    aria-current={isActive ? "page" : undefined}
                    className={`profile-submenu-link${
                      isActive ? " profile-submenu-link-active" : ""
                    }`}
                    href={item.href}
                    key={item.href}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </div>
          </div>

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

