import OrderHandle, { Move } from "./OrderHandle";
import Link from "next/link";
import { inr } from "@/lib/format";

export type Package = {
  id: number; number: string; name: string; slug: string; price_paise: number; edited_photos: number; reels: number;
  makeup: string; makeup_label: string; dress_jewellery: boolean; summary: string; inclusions: string[]; exclusions: string[];
  terms: string; featured_eligible: boolean; is_highlighted: boolean; images: { url: string; alt: string }[];
};

export function PackageGrid({ packages, tone = "light", cta = true, edit, move }: { packages: Package[]; tone?: "light" | "dark"; cta?: boolean; edit?: (p: Package) => void; move?: Move }) {
  const dark = tone === "dark";
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {packages.map((p) => (
        <div key={p.id} data-package={move ? p.id : undefined} className={`relative flex flex-col rounded-[var(--radius-card)] p-6 ${dark ? "bg-white/[.06] ring-1 ring-white/15" : "border border-line bg-white"} ${p.is_highlighted ? (dark ? "ring-2 ring-gold" : "border-2 border-gold") : ""}`}>
          <div className="flex items-center gap-2">
            {move && <OrderHandle group="package" id={p.id} name={p.name} move={move} />}
            <span className={`font-display text-[15px] font-bold ${dark ? "text-gold" : "text-studio"}`}>{p.number}</span>
            {p.is_highlighted && <span className="ml-auto rounded-full bg-gold px-2.5 py-0.5 text-[12px] font-semibold text-white">Popular</span>}
          </div>
          <h3 className="mt-3 text-[22px]">{p.name}</h3>
          <p className="mt-1 font-display text-[34px] font-bold tracking-[-0.04em]">{inr(p.price_paise, { decimals: p.price_paise % 100 !== 0 })}</p>
          {p.summary && <p className="mt-3 whitespace-pre-line text-sm">{p.summary}</p>}
          {p.images.length > 0 && <div className="mt-4 grid grid-cols-2 gap-2">{p.images.map(photo =>
            <img key={photo.url} src={photo.url} alt={photo.alt} loading="lazy" className="aspect-[4/5] w-full rounded-lg object-cover" />
          )}</div>}
          <ul className={`mt-4 space-y-2 text-[14.5px] ${dark ? "text-white/90" : ""}`}>
            {p.inclusions.map((x) => (
              <li key={x} className="flex gap-2"><span aria-hidden className={dark ? "text-gold" : "text-forest"}>✓</span>{x}</li>
            ))}
            {p.exclusions.map((x) => (
              <li key={x} className={`flex gap-2 ${dark ? "text-white/50" : "text-muted"}`}><span aria-hidden>–</span><span><span className="sr-only">Not included: </span>{x}</span></li>
            ))}
          </ul>
          <details className="mt-5 text-sm">
            <summary className="cursor-pointer font-semibold">Shoot details</summary>
            <p className="mt-3">{p.edited_photos} edited photos · {p.reels} reels</p>
            <p>{p.makeup_label}</p>
            <p>Dress &amp; jewellery rental {p.dress_jewellery ? "included" : "not included"}</p>
            {p.terms && <p className="mt-3 whitespace-pre-line">{p.terms}</p>}
          </details>
          {edit && <button className="mt-6 rounded-full bg-white px-4 py-2 text-sm font-semibold text-forest" onClick={() => edit(p)}>Edit package</button>}
          {cta && (
            <Link href={`/model/requests?package=${p.slug}`} className={`mt-6 inline-flex h-11 items-center justify-center rounded-full text-sm font-semibold ${dark ? "bg-white text-forest hover:bg-blush" : "bg-studio text-white hover:bg-studio-dark"}`}>
              Book portfolio shoot
            </Link>
          )}
        </div>
      ))}
    </div>
  );
}
