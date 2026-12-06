"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect } from "react";
import {
  ActivityIcon,
  ChatIcon,
  CloseIcon,
  DashboardIcon,
  LogoMark,
  MemoryIcon,
  MenuIcon,
  PlansIcon,
  SettingsIcon,
  TasksIcon,
} from "@/components/icons";
import { Avatar } from "@/components/ui";
import { user } from "@/lib/data";
import { useState } from "react";

const nav = [
  { href: "/", label: "Dashboard", icon: DashboardIcon },
  { href: "/chat", label: "Chat", icon: ChatIcon },
  { href: "/tasks", label: "Tasks", icon: TasksIcon },
  { href: "/plans", label: "Plans", icon: PlansIcon },
  { href: "/memory", label: "Memory", icon: MemoryIcon },
  { href: "/activity", label: "Activity", icon: ActivityIcon },
  { href: "/settings", label: "Settings", icon: SettingsIcon },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-1 flex-col gap-1 px-3">
      {nav.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              active
                ? "bg-ink-800 text-zinc-100"
                : "text-zinc-400 hover:bg-ink-800/60 hover:text-zinc-200"
            }`}
          >
            <Icon className={`h-4.5 w-4.5 ${active ? "text-accent-400" : ""}`} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

function SidebarFooter() {
  return (
    <div className="border-t border-ink-700/60 p-3">
      <Link
        href="/settings"
        className="flex items-center gap-3 rounded-lg px-2 py-2 transition-colors hover:bg-ink-800/60"
      >
        <Avatar initials={user.initials} className="h-8 w-8 text-xs" />
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-zinc-200">{user.name}</p>
          <p className="truncate text-xs text-zinc-500">{user.role}</p>
        </div>
      </Link>
    </div>
  );
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    document.body.style.overflow = open ? "hidden" : "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [open]);

  return (
    <div className="min-h-screen bg-ink-950">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-ink-700/60 bg-ink-900/60 backdrop-blur lg:flex">
        <div className="flex h-16 items-center gap-2.5 px-5">
          <LogoMark className="h-8 w-8" />
          <span className="text-lg font-semibold tracking-tight text-zinc-100">Orchestr</span>
        </div>
        <NavLinks />
        <SidebarFooter />
      </aside>

      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-64 flex-col border-r border-ink-700/60 bg-ink-900">
            <div className="flex h-16 items-center justify-between px-5">
              <div className="flex items-center gap-2.5">
                <LogoMark className="h-8 w-8" />
                <span className="text-lg font-semibold tracking-tight text-zinc-100">Orchestr</span>
              </div>
              <button
                onClick={() => setOpen(false)}
                className="rounded-lg p-1.5 text-zinc-400 hover:bg-ink-800 hover:text-zinc-200"
                aria-label="Close menu"
              >
                <CloseIcon className="h-5 w-5" />
              </button>
            </div>
            <NavLinks onNavigate={() => setOpen(false)} />
            <SidebarFooter />
          </aside>
        </div>
      )}

      {/* Main column */}
      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-ink-700/60 bg-ink-950/80 px-4 backdrop-blur lg:hidden">
          <button
            onClick={() => setOpen(true)}
            className="rounded-lg p-2 text-zinc-400 hover:bg-ink-800 hover:text-zinc-200"
            aria-label="Open menu"
          >
            <MenuIcon className="h-5 w-5" />
          </button>
          <div className="flex items-center gap-2">
            <LogoMark className="h-6 w-6" />
            <span className="font-semibold text-zinc-100">Orchestr</span>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}
