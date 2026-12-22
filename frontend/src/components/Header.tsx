"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

const NAV = [
  { href: "/how-it-works", label: "How it works" },
  { href: "/about", label: "About" },
  { href: "/contact", label: "Contact" },
];

export function Logo({ name }: { name: string }) {
  return (
    <Link href="/" className="flex items-center gap-2.5" aria-label={`${name} home`}>
      <span className="relative inline-block h-8 w-8 overflow-hidden rounded-full bg-blush" aria-hidden>
        <span className="absolute inset-x-1.5 bottom-0 top-2 rounded-t-full bg-studio" />
      </span>
      <span className="font-display text-[19px] font-bold tracking-[-0.04em]">{name}</span>
    </Link>
  );
}

export default function Header() {
  const { me, site, logout } = useSession();
  const path = usePathname();
  const [exitError, setExitError] = useState(false);
  async function stopAccess() {
    try {
      await api("/auth/assist/stop", { method: "POST" });
      window.location.replace("/staff/accounts/user/");
    } catch {
      setExitError(true);
    }
  }
  const links = me?.assisted ? [] : [
    ...(me?.role === "client" ? [
      { href: "/talent", label: "Find models" }, { href: "/brand/gigs", label: "My gigs" },
    ] : me?.role === "model" ? [
      { href: "/model/gigs", label: "Find gigs" },
    ] : []),
    { href: "/packages", label: "Portfolio shoots" },
    ...NAV,
  ];
  const [open, setOpen] = useState(false);
  const [acct, setAcct] = useState(false);
  useEffect(() => {
    setOpen(false);
    setAcct(false);
  }, [path]);
  const portal = me?.role === "model" ? [
    { href: "/model/gigs", label: "Find gigs" },
    { href: "/model/dashboard", label: "Dashboard" },
    { href: "/model/profile", label: "Edit profile" },
    { href: "/model/photos", label: "Photos & video" },
    { href: "/model/requests", label: "Shoot requests" },
    { href: "/model/bookings", label: "Bookings" },
    { href: "/model/settings", label: "Account settings" },
  ] : me?.role === "client" ? [
    { href: "/brand/gigs", label: "My gigs" },
    { href: "/brand/enquiries", label: "My enquiries" },
    { href: "/brand/shortlist", label: "Shortlist" },
    { href: "/brand/enquiry/new", label: "New enquiry" },
    { href: "/brand/company", label: "Company profile" },
    { href: "/brand/settings", label: "Account settings" },
  ] : [];
  return (
    <header className="sticky top-0 z-40 border-b border-line/70 bg-white/90 backdrop-blur">
      {me?.assisted && (
        <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-1 bg-ink px-4 py-2 text-sm text-white">
          <span>Admin access · Editing <strong className="break-all">{me.email}</strong></span>
          <button className="rounded-full bg-white px-4 py-1 font-semibold text-ink" onClick={stopAccess}>Return to admin</button>
          {exitError && <span role="alert">Couldn’t end access. Reload and try again.</span>}
        </div>
      )}
      <div className="mx-auto flex h-16 max-w-[1240px] items-center justify-between gap-4 px-5">
        <Logo name={site?.agency_name || "Agency"} />
        <nav className="hidden items-center gap-1 lg:flex" aria-label="Main">
          {links.map((n) => (
            <Link key={n.href} href={n.href} className={`rounded-full px-3.5 py-2 text-[14.5px] font-medium transition hover:bg-cloud ${path.startsWith(n.href) ? "text-studio" : ""}`}>
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-2">
          {me?.authenticated ? (
            <div className="relative">
              <button onClick={() => setAcct((v) => !v)} aria-expanded={acct} className="flex h-10 items-center gap-2 rounded-full border border-line pl-3 pr-2 text-sm font-medium hover:border-ink/40">
                <span className="hidden max-w-[140px] truncate sm:inline">{me.organization?.name || me.model?.display_name || me.email}</span>
                <span className="relative flex h-7 w-7 items-center justify-center rounded-full bg-blush text-[12px] font-bold text-studio">
                  {(me.email || "?")[0].toUpperCase()}
                  {!!me.unread_notifications && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-studio ring-2 ring-white" />}
                </span>
              </button>
              {acct && (
                <div className="absolute right-0 mt-2 w-60 rounded-2xl border border-line bg-white p-2 shadow-[0_18px_50px_-20px_rgba(35,39,43,.35)]">
                  {portal.filter(p => !me?.assisted || ["/model/profile", "/model/photos", "/brand/company"].includes(p.href)).map((p) => (
                    <Link key={p.href} href={p.href} className="block rounded-xl px-3 py-2 text-sm hover:bg-cloud">{p.label}</Link>
                  ))}
                  <Link href="/notifications" className="flex justify-between rounded-xl px-3 py-2 text-sm hover:bg-cloud">
                    Notifications {!!me.unread_notifications && <span className="rounded-full bg-studio px-2 text-[12px] text-white">{me.unread_notifications}</span>}
                  </Link>
                  <button onClick={me?.assisted ? stopAccess : logout} className="block w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-cloud">{me?.assisted ? "Return to admin" : "Sign out"}</button>
                </div>
              )}
            </div>
          ) : me ? (
            <>
              <Link href="/login" className="hidden rounded-full px-3.5 py-2 text-sm font-semibold hover:bg-cloud sm:inline-flex">Sign in</Link>
              <Link href="/register" className="inline-flex h-10 items-center rounded-full bg-studio px-4 text-sm font-semibold text-white hover:bg-studio-dark">Join</Link>
            </>
          ) : null}
          <button className="flex h-10 w-10 items-center justify-center rounded-full hover:bg-cloud lg:hidden" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label="Menu">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">{open ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}</svg>
          </button>
        </div>
      </div>
      {open && (
        <nav className="border-t border-line bg-white px-5 py-3 lg:hidden" aria-label="Mobile">
          {links.map((n) => (
            <Link key={n.href} href={n.href} className="block rounded-xl px-2 py-3 text-[16px] font-medium">{n.label}</Link>
          ))}
          {!me?.authenticated && <Link href="/login" className="block rounded-xl px-2 py-3 text-[16px] font-medium">Sign in</Link>}
        </nav>
      )}
    </header>
  );
}
