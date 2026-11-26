"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { post } from "@/lib/api";
import { useSession } from "./session";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/reports", label: "Reports" },
  { href: "/medications", label: "Medications" },
  { href: "/health", label: "Health history" },
  { href: "/what-if", label: "What-if" },
];

function active(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  async function signOut() {
    await post("/auth/logout").catch(() => undefined);
    router.replace("/login");
  }

  return (
    <div className="min-h-screen md:grid md:grid-cols-[15rem_1fr] print:block">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:p-2 print:hidden">
        Skip to content
      </a>
      <header className="border-b border-line bg-ink text-white md:min-h-screen md:border-b-0 print:hidden">
        <div className="flex items-center justify-between px-5 py-4 md:block md:py-6">
          <Link href="/" className="block">
            <span className="font-display text-xl font-semibold">MedGuardian</span>
            <span className="block text-xs text-white/70">Interaction risk</span>
          </Link>
          <button
            className="rounded px-2 py-1 text-sm ring-1 ring-white/30 md:hidden"
            aria-expanded={open}
            aria-controls="nav"
            onClick={() => setOpen((o) => !o)}
          >
            Menu
          </button>
        </div>
        <nav id="nav" aria-label="Main" className={`${open ? "block" : "hidden"} pb-4 md:block`}>
          <ul>
            {NAV.map((n) => (
              <li key={n.href}>
                <Link
                  href={n.href}
                  onClick={() => setOpen(false)}
                  aria-current={active(pathname, n.href) ? "page" : undefined}
                  className={`block border-l-4 px-4 py-2 text-[15px] ${
                    active(pathname, n.href)
                      ? "border-white bg-white/10 font-bold"
                      : "border-transparent text-white/80 hover:bg-white/5 hover:text-white"
                  }`}
                >
                  {n.label}
                </Link>
              </li>
            ))}
          </ul>
          <div className="mt-6 border-t border-white/15 px-5 pt-4 text-sm">
            <p className="truncate text-white/70" title={me.user.email}>
              {me.patient?.display_name || me.user.email}
            </p>
            <button onClick={signOut} className="mt-2 font-semibold text-white underline-offset-2 hover:underline">
              Sign out
            </button>
          </div>
        </nav>
      </header>
      <div className="flex min-w-0 flex-col">
        <main id="main" className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 sm:px-8 sm:py-10 print:max-w-none print:p-0">
          {children}
        </main>
      </div>
    </div>
  );
}
