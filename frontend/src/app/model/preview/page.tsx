"use client";
import { useState } from "react";
import { useApi, useCatalog } from "@/lib/session";
import { MyProfile } from "@/lib/model";
import { FeaturedBadge, VerifiedBadge } from "@/components/Badges";
import { Alert, Spinner } from "@/components/ui";

export default function Preview() {
  const { data: p, loading } = useApi<MyProfile>("/model/me");
  const c = useCatalog();
  const [i, setI] = useState(0);
  if (loading || !p || !c) return <Spinner />;
  const photos = [...p.media.filter((m) => m.moderation_state !== "rejected")].sort((a, b) => Number(b.is_cover) - Number(a.is_cover));
  const city = c.cities.find((x) => x.id === (p.current_city ?? p.home_city))?.name;
  const langs = p.languages.map((l) => c.languages.find((x) => x.id === l.id)?.name).filter(Boolean).join(", ");
  const cats = p.category_ids.map((id) => c.categories.find((x) => x.id === id)?.name).filter(Boolean);
  return (
    <div>
      <h1 className="text-[36px]">Profile preview</h1>
      <div className="mt-3"><Alert>This is roughly how brands will see your profile. Photos appear when your profile goes live. Your intro video appears after approval. Your rate, contact details and Instagram handle are never shown.</Alert></div>
      <div className="mt-8 grid gap-8 lg:grid-cols-[1fr_1fr]">
        <div>
          {photos.length ? (
            <>
              <div className="backdrop-sweep overflow-hidden rounded-[var(--radius-card)]">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={photos[i]?.preview_url} alt="" className="mx-auto max-h-[70vh] object-contain" />
              </div>
              <div className="mt-3 flex gap-2 overflow-x-auto">{photos.map((m, k) => (
                <button key={m.id} onClick={() => setI(k)} className={`h-20 w-16 shrink-0 overflow-hidden rounded-lg ring-2 ${k === i ? "ring-studio" : "ring-transparent"}`} aria-label={`Photo ${k + 1}`}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={m.thumb_url} alt="" className="h-full w-full object-cover" />
                </button>
              ))}</div>
            </>
          ) : <div className="backdrop-sweep aspect-[4/5] rounded-[var(--radius-card)]" />}
          {p.intro?.url && <video aria-label="Intro video" className="mt-4 max-h-96 w-full rounded-2xl bg-ink" controls playsInline preload="metadata" src={p.intro.url} />}
        </div>
        <div>
          <div className="flex gap-2">{p.badges.some((b) => b.type === "featured") && <FeaturedBadge />}{p.badges.some((b) => b.type === "verified") && <VerifiedBadge />}</div>
          <h2 className="mt-3 text-[44px]">{p.display_name || `Model ${p.public_id}`}</h2>
          <p className="text-muted">Model ID {p.public_id}{city ? ` · ${city}` : ""}</p>
          <div className="mt-4 flex flex-wrap gap-2">{cats.map((x) => <span key={x} className="rounded-full bg-cloud px-3 py-1 text-[13px]">{x}</span>)}</div>
          {p.bio && <p className="mt-6 whitespace-pre-line">{p.bio}</p>}
          <dl className="mt-6 divide-y divide-line border-y border-line text-[15px]">
            {[["Age", p.age ? `${p.age} years` : "—"], ["Languages", langs || "—"], ["Height", p.height_cm ? `${p.height_cm} cm` : "—"], ["Measurements", p.show_measurements ? p.measurements || "—" : "Hidden"], ["Instagram reach", p.instagram.followers_approved != null ? `${p.instagram.followers_approved.toLocaleString("en-IN")} followers` : "Shown after review"]].map(([k, v]) => (
              <div key={k} className="grid grid-cols-[140px_1fr] py-3"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
        </div>
      </div>
    </div>
  );
}
