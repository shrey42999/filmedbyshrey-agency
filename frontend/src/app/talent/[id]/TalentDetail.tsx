"use client";
import Link from "next/link";
import { useState } from "react";
import { useApi, useSession } from "@/lib/session";
import { inr, date } from "@/lib/format";
import { FeaturedBadge, VerifiedBadge } from "@/components/Badges";
import { Portrait } from "@/components/ModelCard";
import { Alert, Empty, LinkButton, Spinner } from "@/components/ui";
import ShortlistButton from "@/components/ShortlistButton";

type Detail = {
  intro_url?: string | null;
  public_id: string; display_name: string; base_city: string | null; base_state: string | null; categories: string[]; verified: boolean; featured: boolean;
  cover_url: string | null; preview: boolean; age?: number; gender?: string; languages?: string[]; followers_display?: string; followers_band?: string;
  followers_status?: string; experience?: string; pricing?: { mode: string; amount_paise?: number; hours?: number }; base_area?: string; work_locations?: string[];
  travel_preference?: string; languages_detail?: { name: string; proficiency: string | null }[]; experience_years?: number; experience_notes?: string;
  height_cm?: number; measurements?: string | null; appearance?: string | null; bio?: string; skills?: string; availability_notes?: string;
  available_from?: string | null; followers_checked_at?: string | null; gallery?: { id: string; url: string; thumb_url: string; width: number; height: number }[]; shortlisted?: boolean;
};

export default function TalentDetail({ id }: { id: string }) {
  const { data: m, error, loading } = useApi<Detail>(`/talent/${encodeURIComponent(id)}`);
  const { me } = useSession();
  const [active, setActive] = useState(0);
  if (loading) return <div className="mx-auto max-w-[1240px] px-5"><Spinner /></div>;
  if (error || !m)
    return (
      <div className="mx-auto max-w-[1240px] px-5 pt-16">
        {error?.status === 401 ? (
          <Empty title="Sign in to view this profile" action={<LinkButton href={`/login?next=/talent/${id}`}>Sign in</LinkButton>}>Profiles are available to registered brand accounts.</Empty>
        ) : (
          <Empty title="This profile isn't available" action={<LinkButton href="/talent" variant="outline">Back to all models</LinkButton>}>It may have been unpublished. Browse other models or send us a general brief.</Empty>
        )}
      </div>
    );
  const gallery = m.gallery?.length ? m.gallery : m.cover_url ? [{ id: "cover", url: m.cover_url, thumb_url: m.cover_url, width: 0, height: 0 }] : [];
  const isClient = me?.role === "client";
  const facts: [string, React.ReactNode][] = m.preview ? [] : ([
    ["Age", m.age ? `${m.age} years` : null],
    ["Gender", m.gender],
    ["Based in", [m.base_area, m.base_city, m.base_state].filter(Boolean).join(", ")],
    ["Travel", m.travel_preference],
    ["Works in", m.work_locations?.length ? m.work_locations.join("; ") : null],
    ["Languages", m.languages_detail?.map((l) => (l.proficiency ? `${l.name} (${l.proficiency.toLowerCase()})` : l.name)).join(", ")],
    ["Experience", [m.experience, m.experience_years ? `${m.experience_years} yrs` : null].filter(Boolean).join(", ")],
    ["Height", m.height_cm ? `${m.height_cm} cm` : null],
    ["Measurements", m.measurements],
    ["Appearance", m.appearance],
    ["Instagram reach", m.followers_display ? <>{m.followers_display} followers <span className="text-muted">({m.followers_status === "agency_checked" ? `agency checked${m.followers_checked_at ? ` ${date(m.followers_checked_at)}` : ""}` : m.followers_status === "unverified" ? "self-reported, unverified" : "self-reported, reviewed"})</span></> : "Not provided"],
    ["Availability", [m.availability_notes, m.available_from ? `from ${date(m.available_from)}` : null].filter(Boolean).join(" · ") || null],
  ] as [string, React.ReactNode][]).filter(([, v]) => v);

  return (
    <div className="mx-auto max-w-[1240px] px-5 pt-8">
      <nav className="mb-6 text-sm text-muted" aria-label="Breadcrumb"><Link href="/talent" className="hover:text-ink">Find models</Link> <span aria-hidden>/</span> {m.public_id}</nav>
      <div className="grid gap-10 lg:grid-cols-[1.15fr_1fr]">
        <div>
          {gallery.length ? (
            <>
              <div className="backdrop-sweep overflow-hidden rounded-[var(--radius-card)]">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={gallery[active].url} alt={`${m.display_name}, photo ${active + 1} of ${gallery.length}`} className="mx-auto max-h-[78vh] w-auto object-contain" />
              </div>
              {gallery.length > 1 && (
                <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
                  {gallery.map((g, i) => (
                    <button key={g.id} onClick={() => setActive(i)} aria-label={`Show photo ${i + 1}`} aria-current={i === active} className={`h-24 w-[76px] shrink-0 overflow-hidden rounded-xl ring-2 ${i === active ? "ring-studio" : "ring-transparent"}`}>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={g.thumb_url} alt="" className="h-full w-full object-cover" />
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : (
            <Portrait src={null} alt={m.display_name} />
          )}
          {m.intro_url && <section className="mt-6">
            <h2 className="mb-3 text-xl">Intro video</h2>
            <video aria-label="Intro video" className="max-h-[70vh] w-full rounded-2xl bg-ink" controls playsInline preload="metadata" src={m.intro_url} />
          </section>}
        </div>
        <div>
          <div className="flex flex-wrap gap-2">
            {m.featured && <FeaturedBadge />}
            {m.verified && <VerifiedBadge />}
          </div>
          <h1 className="mt-3 text-[40px] sm:text-[52px]">{m.display_name}</h1>
          <p className="mt-1 text-muted">Model ID {m.public_id}{m.base_city ? ` · ${m.base_city}` : ""}</p>
          {m.categories.length > 0 && (
            <div className="mt-4 flex flex-wrap gap-2">{m.categories.map((c) => <span key={c} className="rounded-full bg-cloud px-3 py-1 text-[13px] font-medium">{c}</span>)}</div>
          )}

          {m.preview ? (
            <div className="mt-8 space-y-4">
              <Alert>Sign in with a brand account to see this model's age, languages, reach, full gallery and to send a booking enquiry.</Alert>
              <div className="flex flex-wrap gap-2"><LinkButton href={`/login?next=/talent/${m.public_id}`}>Sign in</LinkButton><LinkButton href="/register/brand" variant="outline">Create a brand account</LinkButton></div>
            </div>
          ) : (
            <>
              {m.pricing?.mode === "rate" && m.pricing.amount_paise ? (
                <p className="mt-6 font-display text-2xl font-bold">From {inr(m.pricing.amount_paise)} <span className="text-base font-medium text-muted">per session{m.pricing.hours ? ` (${m.pricing.hours} hrs)` : ""}</span></p>
              ) : (
                <p className="mt-6 text-[15px] text-muted">Rates on request — the agency prepares a quotation for your campaign.</p>
              )}
              <div className="mt-6 flex flex-wrap gap-3">
                {isClient ? (
                  <>
                    <LinkButton href={`/brand/enquiry/new?models=${m.public_id}`} size="lg">Send booking enquiry</LinkButton>
                    <ShortlistButton publicId={m.public_id} initial={!!m.shortlisted} />
                  </>
                ) : me?.authenticated ? (
                  <Alert>Booking enquiries are sent from brand accounts.</Alert>
                ) : (
                  <LinkButton href={`/login?next=/brand/enquiry/new?models=${m.public_id}`} size="lg">Sign in to enquire</LinkButton>
                )}
              </div>
              <p className="mt-3 text-[13px] text-muted">All communication goes through the agency. We don't share models' contact details or social accounts.</p>
              {m.bio && <p className="mt-8 whitespace-pre-line text-[16.5px]">{m.bio}</p>}
              {m.skills && <p className="mt-3 text-[15px]"><span className="font-semibold">Skills:</span> {m.skills}</p>}
              <dl className="mt-8 divide-y divide-line border-y border-line">
                {facts.map(([k, v]) => (
                  <div key={k} className="grid grid-cols-[130px_1fr] gap-4 py-3 text-[15px]">
                    <dt className="text-muted">{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
              {m.experience_notes && <p className="mt-6 whitespace-pre-line text-[15px] text-muted">{m.experience_notes}</p>}
            </>
          )}
          <p className="mt-10 text-[13px] text-muted">Is this your photo or is something wrong with this profile? <Link href={`/contact?topic=report&model=${m.public_id}`} className="underline">Report it</Link>.</p>
        </div>
      </div>
    </div>
  );
}
