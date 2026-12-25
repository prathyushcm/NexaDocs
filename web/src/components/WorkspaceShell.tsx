"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { AuthenticatedUserSummary } from "@/lib/auth/server";
import { BrandMark } from "./BrandMark";
import { Icon, type IconName } from "./Icons";
import { ThemeToggle } from "./ThemeToggle";

interface NavItem {
  href: string;
  label: string;
  icon: IconName;
}

const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: "dashboard" },
  { href: "/documents", label: "Documents", icon: "documents" },
  { href: "/chat", label: "Chat", icon: "chat" },
  { href: "/knowledge-base", label: "Knowledge Base", icon: "database" },
  { href: "/evaluation", label: "Evaluation", icon: "evaluation" },
  { href: "/settings", label: "Settings", icon: "settings" },
];

export function WorkspaceShell({
  user,
  children,
}: {
  user: AuthenticatedUserSummary;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!menuOpen && !mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        setMobileOpen(false);
      }
    };
    const onMouseDown = (e: MouseEvent) => {
      if (menuOpen && menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onMouseDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onMouseDown);
    };
  }, [menuOpen, mobileOpen]);

  const activeItem =
    NAV_ITEMS.find(
      (item) => pathname === item.href || pathname.startsWith(`${item.href}/`),
    ) ?? NAV_ITEMS[0];

  function renderNavLinks(isCompact: boolean, closeDrawer?: () => void) {
    return (
      <nav aria-label="Workspace navigation" className="space-y-1">
        {NAV_ITEMS.map((item) => {
          const active =
            pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={closeDrawer}
              title={isCompact ? item.label : undefined}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                active
                  ? "border border-gold/40 bg-gold-soft text-gold"
                  : "border border-transparent text-muted hover:bg-surface-elevated hover:text-foreground"
              } ${isCompact ? "justify-center px-2" : ""}`}
            >
              <Icon name={item.icon} size={18} />
              {!isCompact ? <span className="truncate">{item.label}</span> : null}
            </Link>
          );
        })}
      </nav>
    );
  }

  return (
    <div className="flex min-h-full bg-background text-foreground">
      {/* Desktop Sidebar */}
      <aside
        className={`hidden shrink-0 flex-col border-r border-border-subtle bg-surface transition-[width] duration-200 md:flex ${
          collapsed ? "w-[74px]" : "w-64"
        }`}
      >
        <div
          className={`flex h-16 items-center border-b border-border-subtle px-4 ${
            collapsed ? "justify-center" : "justify-between"
          }`}
        >
          <Link
            href="/dashboard"
            className="flex items-center gap-2.5 overflow-hidden hover:opacity-90"
            title="NexaDocs Dashboard"
          >
            <BrandMark />
            {!collapsed ? (
              <div className="min-w-0 leading-tight">
                <div className="truncate text-sm font-bold tracking-tight text-foreground">
                  NexaDocs
                </div>
                <div className="truncate text-[10px] font-medium text-gold">
                  Document Workspace
                </div>
              </div>
            ) : null}
          </Link>
          {!collapsed ? (
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted transition-colors hover:bg-surface-elevated hover:text-foreground"
            >
              <Icon name="panelLeft" size={16} />
            </button>
          ) : null}
        </div>

        <div className="flex-1 overflow-y-auto p-3">
          {renderNavLinks(collapsed)}
        </div>

        <div className="border-t border-border-subtle p-3">
          {collapsed ? (
            <button
              type="button"
              onClick={() => setCollapsed(false)}
              aria-label="Expand sidebar"
              title="Expand sidebar"
              className="flex w-full items-center justify-center rounded-xl border border-border-subtle py-2.5 text-muted transition-colors hover:border-gold hover:text-gold"
            >
              <Icon name="panelLeft" size={16} />
            </button>
          ) : (
            <div className="space-y-1.5 text-xs">
              <Link
                href="/help"
                className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 font-medium text-muted transition-colors hover:bg-surface-elevated hover:text-gold"
              >
                <Icon name="info" size={14} />
                Help Center
              </Link>
              <Link
                href="/contact"
                className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 font-medium text-muted transition-colors hover:bg-surface-elevated hover:text-gold"
              >
                <Icon name="chat" size={14} />
                Contact &amp; Support
              </Link>
            </div>
          )}
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-50 flex md:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex w-72 max-w-[85vw] flex-col border-r border-border-subtle bg-surface shadow-2xl">
            <div className="flex h-16 items-center justify-between border-b border-border-subtle px-4">
              <Link
                href="/dashboard"
                onClick={() => setMobileOpen(false)}
                className="flex items-center gap-2.5"
              >
                <BrandMark />
                <span className="text-sm font-bold text-foreground">NexaDocs</span>
              </Link>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted hover:bg-surface-elevated hover:text-foreground"
              >
                <Icon name="close" size={18} />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-3">
              {renderNavLinks(false, () => setMobileOpen(false))}
            </div>
            <div className="border-t border-border-subtle p-4 space-y-2 text-xs text-muted">
              <Link
                href="/help"
                onClick={() => setMobileOpen(false)}
                className="block font-medium hover:text-gold"
              >
                Help Center
              </Link>
              <Link
                href="/contact"
                onClick={() => setMobileOpen(false)}
                className="block font-medium hover:text-gold"
              >
                Contact &amp; Support
              </Link>
            </div>
          </aside>
        </div>
      ) : null}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border-subtle bg-background/90 px-4 backdrop-blur-md sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-border-subtle bg-surface text-muted hover:border-gold hover:text-foreground md:hidden"
            >
              <Icon name="menu" size={18} />
            </button>
            <div className="truncate text-sm font-semibold text-foreground">
              {activeItem.label}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <ThemeToggle />

            <div ref={menuRef} className="relative">
              <button
                type="button"
                onClick={() => setMenuOpen((prev) => !prev)}
                aria-expanded={menuOpen}
                aria-label="Account menu"
                className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-gold/50 bg-gold-soft text-xs font-bold text-gold transition-colors hover:border-gold"
              >
                {user.initials}
              </button>

              {menuOpen ? (
                <div className="nexa-card absolute right-0 mt-2 w-60 rounded-xl p-2 z-40">
                  <div className="border-b border-border-subtle px-3 py-2">
                    <div className="truncate text-xs font-semibold text-foreground">
                      {user.fullName}
                    </div>
                    <div className="truncate text-[11px] text-subtle">
                      {user.email}
                    </div>
                  </div>
                  <div className="py-1 text-xs">
                    <Link
                      href="/settings"
                      onClick={() => setMenuOpen(false)}
                      className="flex items-center gap-2 rounded-lg px-3 py-2 text-muted hover:bg-surface-elevated hover:text-foreground"
                    >
                      <Icon name="user" size={14} />
                      Profile &amp; Settings
                    </Link>
                    <form action="/auth/signout" method="post">
                      <button
                        type="submit"
                        className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-muted hover:bg-surface-elevated hover:text-gold"
                      >
                        <Icon name="arrowLeft" size={14} />
                        Sign Out
                      </button>
                    </form>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          {children}
        </main>

        {/* Compact authenticated footer (Privacy, Terms, FAQ only) */}
        <footer className="border-t border-border-subtle px-4 py-4 text-center text-[11px] text-subtle sm:px-6 lg:px-8">
          <div className="mb-1.5 flex flex-wrap items-center justify-center gap-4 text-xs text-muted">
            <Link href="/privacy" className="hover:text-gold">
              Privacy Policy
            </Link>
            <Link href="/terms" className="hover:text-gold">
              Terms of Service
            </Link>
            <Link href="/faq" className="hover:text-gold">
              FAQ
            </Link>
          </div>
          <div>
            © 2026 NexaDocs ·{" "}
            <a
              href="https://www.linkedin.com/in/prathyush-cm-6208b0320/"
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-muted transition-colors hover:text-gold"
            >
              Developed by Prathyush
            </a>
          </div>
        </footer>
      </div>
    </div>
  );
}
