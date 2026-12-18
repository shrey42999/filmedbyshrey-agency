"use client";
import Link from "next/link";
import { useSession } from "@/lib/session";

export default function Footer() {
  const { site, me } = useSession();
  const name = site?.agency_name || "Agency";
  return (
    <footer className="mt-24 bg-ink text-white/80">
      <div className="mx-auto grid max-w-[1240px] gap-10 px-5 py-14 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
        <div>
          <p className="font-display text-2xl font-bold tracking-[-0.04em] text-white">{name}</p>
          <p className="mt-3 max-w-xs text-sm">A managed modeling and casting agency. Brands discover talent here; every booking, payment and contract runs through our team.</p>
          <p className="mt-4 text-sm">Portfolio photography by <span className="text-white">{site?.photography_partner || "Filmed by Shrey"}</span>.</p>
        </div>
        <div>
          <p className="text-sm font-semibold text-white">For brands</p>
          <ul className="mt-3 space-y-2 text-sm">
            {me?.role === "client" && <>
              <li><Link href="/talent" className="hover:text-white">Find models</Link></li>
              <li><Link href="/brand/gigs" className="hover:text-white">My gigs</Link></li>
            </>}
            <li><Link href="/how-it-works" className="hover:text-white">How booking works</Link></li>
            {!me?.authenticated && <li><Link href="/register/brand" className="hover:text-white">Create a brand account</Link></li>}
          </ul>
        </div>
        <div>
          <p className="text-sm font-semibold text-white">For models</p>
          <ul className="mt-3 space-y-2 text-sm">
            {!me?.authenticated && <li><Link href="/register/model" className="hover:text-white">Register as a model</Link></li>}
            {me?.role === "model" && <>
              <li><Link href="/packages" className="hover:text-white">Portfolio shoot packages</Link></li>
              <li><Link href="/model/gigs" className="hover:text-white">Find gigs</Link></li>
            </>}
            <li><Link href="/faq" className="hover:text-white">FAQ</Link></li>
          </ul>
        </div>
        <div>
          <p className="text-sm font-semibold text-white">Agency</p>
          <ul className="mt-3 space-y-2 text-sm">
            <li><Link href="/about" className="hover:text-white">About</Link></li>
            <li><Link href="/contact" className="hover:text-white">Contact</Link></li>
            <li><Link href="/terms" className="hover:text-white">Terms</Link></li>
            <li><Link href="/privacy" className="hover:text-white">Privacy</Link></li>
          </ul>
        </div>
      </div>
      <div className="border-t border-white/10">
        <div className="mx-auto flex max-w-[1240px] flex-wrap justify-between gap-2 px-5 py-5 text-[13px] text-white/60">
          <span>© {new Date().getFullYear()} {name}. All rights reserved.</span>
          <span>Model contact details are never shared publicly. Report a profile at <Link href="/contact?topic=report" className="underline">contact</Link>.</span>
        </div>
      </div>
    </footer>
  );
}
