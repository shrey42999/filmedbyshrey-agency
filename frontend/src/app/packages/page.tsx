"use client";
import Link from "next/link";
import { useApi } from "@/lib/session";
import { Spinner } from "@/components/ui";
import { PackageGrid, Package } from "@/components/Packages";
import { inr } from "@/lib/format";

export default function Packages() {
  const { data, loading, error } = useApi<{ results: Package[]; featured_policy_text: string }>("/packages");
  if (loading) return <Spinner />;
  if (error) return <p role="alert" className="p-8">Could not load packages. Please refresh.</p>;
  const pkgs = data?.results || [];
  const images = pkgs.flatMap((p) => p.images).slice(0, 4);
  return (
    <>
      <section className="bg-forest text-white">
        <div className="mx-auto max-w-[1240px] px-5 pb-16 pt-14">
          <p className="text-[14px] font-semibold text-gold">Filmed by Shrey</p>
          <h1 className="mt-3 max-w-3xl text-[42px] sm:text-[58px]">Portfolio shoots that get you seen</h1>
          <p className="mt-5 max-w-2xl text-[17px] text-white/80">Professional photos and reels for your model profile. Choose a package, send an enquiry and our team will contact you to confirm the date, city and payment.</p>
          <div className="mt-12">{pkgs.length ? <PackageGrid packages={pkgs} tone="dark" /> : <p className="text-white/70">Packages will be listed here shortly.</p>}</div>
        </div>
      </section>

      <section className="mx-auto max-w-[1240px] px-5 pt-16">
        <div className="grid gap-10 lg:grid-cols-2">
          <div>
            <h2 className="text-[32px]">Compare what's included</h2>
            <div className="mt-6 overflow-x-auto">
              <table className="w-full min-w-[520px] text-left text-[14.5px]">
                <thead>
                  <tr className="border-b border-line text-muted">
                    <th className="py-3 font-medium">Package</th><th className="py-3 font-medium">Price</th><th className="py-3 font-medium">Edited photos</th><th className="py-3 font-medium">Reel</th><th className="py-3 font-medium">Makeup</th><th className="py-3 font-medium">Dress &amp; jewellery</th>
                  </tr>
                </thead>
                <tbody>
                  {pkgs.map((p) => (
                    <tr key={p.id} className="border-b border-line">
                      <td className="py-3 font-semibold">{p.number} {p.name}</td>
                      <td className="py-3">{inr(p.price_paise)}</td>
                      <td className="py-3">{p.edited_photos}</td>
                      <td className="py-3">{p.reels ? p.reels : "—"}</td>
                      <td className="py-3">{p.makeup === "included" ? "Included, with makeup space" : "Not included"}</td>
                      <td className="py-3">{p.dress_jewellery ? "Rental included" : "Not included"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-4 text-[13.5px] text-muted">Shoot date, duration, location and any travel are confirmed with you by our team before payment.</p>
          </div>
          <div className="rounded-[var(--radius-card)] bg-blush p-8">
            <h2 className="flex items-center gap-2 text-[28px]"><span className="text-gold" aria-hidden>★</span> Become a Featured model</h2>
            <p className="mt-3 text-ink/80">{data?.featured_policy_text}</p>
            <ul className="mt-5 space-y-2 text-[15px]">
              <li>• Featured profiles appear on the home page and can be prioritised in search.</li>
              <li>• You'll get the gold star on your profile card.</li>
              <li>• Featured is separate from identity verification (the blue check).</li>
            </ul>
            <Link href="/model/requests" className="mt-6 inline-flex h-11 items-center rounded-full bg-studio px-6 text-sm font-semibold text-white">Book a portfolio shoot</Link>
          </div>
        </div>
      </section>

      {images.length > 0 && (
        <section className="mx-auto max-w-[1240px] px-5 pt-16">
          <h2 className="text-[32px]">Sample work</h2>
          <div className="mt-6 grid grid-cols-2 gap-4 md:grid-cols-4">
            {images.map((im) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img key={im.url} src={im.url} alt={im.alt} className="aspect-[4/5] w-full rounded-[var(--radius-card)] object-cover" loading="lazy" />
            ))}
          </div>
        </section>
      )}

      <section className="mx-auto max-w-[1240px] px-5 pt-16">
        <h2 className="text-[32px]">How booking a shoot works</h2>
        <ol className="mt-6 grid gap-4 md:grid-cols-4">
          {[
            ["Choose a package", "Pick the package that suits you and send an enquiry with your preferred date and city."],
            ["We confirm details", "Our team contacts you privately to confirm the shoot, final quotation and advance."],
            ["Shoot with Filmed by Shrey", "Turn up and shoot. Edited photos and your reel are delivered after editing."],
            ["Update your profile", "With your consent we add the photos to your profile and review Featured eligibility."],
          ].map(([t, d], i) => (
            <li key={t} className="rounded-[var(--radius-card)] border border-line p-6">
              <span className="font-display text-[26px] font-bold text-studio">{i + 1}</span>
              <p className="mt-2 font-semibold">{t}</p>
              <p className="mt-1 text-[14.5px] text-muted">{d}</p>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
