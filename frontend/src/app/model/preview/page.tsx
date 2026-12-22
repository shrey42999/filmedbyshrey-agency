"use client";
import { useState } from "react";
import { useApi, useCatalog, useSession } from "@/lib/session";
import { MyProfile } from "@/lib/model";
import { FeaturedBadge, VerifiedBadge } from "@/components/Badges";
import { api, ApiError } from "@/lib/api";
import { Alert, Button, Card, Checkbox, ErrorList, LinkButton, Spinner } from "@/components/ui";

export default function Preview() {
  const { refresh } = useSession();
  const [consent, setConsent] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [message, setMessage] = useState("");
  const { data: p, loading, setData } = useApi<MyProfile>("/model/me");
  const c = useCatalog();
  const [i, setI] = useState(0);
  if (loading || !p || !c) return <Spinner />;
  const photos = [...p.media.filter((m) => m.moderation_state !== "rejected")].sort((a, b) => Number(b.is_cover) - Number(a.is_cover));
  const canSubmit = ["draft", "changes_requested", "rejected"].includes(p.status);
  const checked = consent ?? (canSubmit ? false : p.publish_consent);
  const needsDetails = p.detail_problems.length > 0;
  if (canSubmit && (needsDetails || photos.length < p.min_photos)) return (
    <Card>
      <h1 className="mb-5 text-2xl">{needsDetails ? "Complete your details before previewing" : "Upload a photo before previewing"}</h1>
      <LinkButton href={needsDetails ? "/model/profile" : "/model/photos"}>{needsDetails ? "Go to details" : "Go to photos"}</LinkButton>
    </Card>
  );
  async function saveConsent() {
    if (busy || (canSubmit && !checked)) return;
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      const result = await api<MyProfile>(canSubmit ? "/model/me/submit" : "/model/me", {
        method: canSubmit ? "POST" : "PATCH", body: { publish_consent: checked },
      });
      setData(result);
      setConsent(null);
      setMessage(canSubmit ? "Your profile has been submitted for review." : "Publishing consent updated.");
      await refresh();
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  }
  const city = c.cities.find((x) => x.id === (p.current_city ?? p.home_city))?.name;
  const langs = p.languages.map((l) => c.languages.find((x) => x.id === l.id)?.name).filter(Boolean).join(", ");
  const cats = p.category_ids.map((id) => c.categories.find((x) => x.id === id)?.name).filter(Boolean);
  return (
    <div>
      <p className="text-sm font-semibold text-studio">Step 3 of 3</p>
      <h1 className="text-[36px]">Profile preview</h1>
      <div className="mt-3"><Alert>This is roughly how brands will see your profile. Your photos and any processed intro video appear when your profile goes live. Your rate, contact details and Instagram handle are never shown.</Alert></div>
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
          <p className="text-muted">Model ID {p.public_id}{city ? ` · ${[p.current_area, city].filter(Boolean).join(", ")}` : ""}</p>
          <div className="mt-4 flex flex-wrap gap-2">{cats.map((x) => <span key={x} className="rounded-full bg-cloud px-3 py-1 text-[13px]">{x}</span>)}</div>
          {p.bio && <p className="mt-6 whitespace-pre-line">{p.bio}</p>}
          <dl className="mt-6 divide-y divide-line border-y border-line text-[15px]">
            {[["Age", p.age ? `${p.age} years` : "—"], ["Languages", langs || "—"], ["Height", p.height_cm ? `${p.height_cm} cm` : "—"], ["Measurements", p.show_measurements ? p.measurements || "—" : "Hidden"], ["Instagram reach", p.instagram.followers_approved != null ? `${p.instagram.followers_approved.toLocaleString("en-IN")} followers` : "Shown after review"]].map(([k, v]) => (
              <div key={k} className="grid grid-cols-[140px_1fr] py-3"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
        </div>
      </div>
      <Card className="mt-8 space-y-4">
        {message && <Alert tone="success">{message}</Alert>}
        {!canSubmit && <p className="font-semibold">{p.status_label}</p>}
        {!["suspended", "archived"].includes(p.status) && <>
          <h2 className="text-xl">Publishing consent</h2>
          <Checkbox checked={checked} onChange={setConsent}
            label="I consent to the agency showing my approved profile details, photos and intro video to authorised brand accounts."
            hint="You can withdraw consent here at any time. This hides a live profile immediately." />
          <ErrorList error={error} />
          <div className="flex flex-wrap gap-3">
            <LinkButton href="/model/photos" variant="outline">Back to photos</LinkButton>
            {canSubmit
              ? <Button disabled={!checked || busy} busy={busy} onClick={saveConsent}>Save and submit for review</Button>
              : <Button disabled={checked === p.publish_consent || busy} busy={busy} onClick={saveConsent}>Save consent</Button>}
          </div>
        </>}
      </Card>
    </div>
  );
}
