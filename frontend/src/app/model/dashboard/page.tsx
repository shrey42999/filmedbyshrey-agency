"use client";
import Link from "next/link";
import { useApi } from "@/lib/session";
import { MyProfile, STATUS_HELP, STATUS_TONE } from "@/lib/model";
import { date } from "@/lib/format";
import { FeaturedBadge, VerifiedBadge } from "@/components/Badges";
import { Alert, Card, LinkButton, Spinner, StatusPill } from "@/components/ui";

export default function Dashboard() {
  const { data: p, loading } = useApi<MyProfile>("/model/me");
  const { data: reqs } = useApi<any[]>("/model/portfolio-enquiries");
  const { data: bookings } = useApi<any[]>("/model/bookings");
  if (loading || !p) return <Spinner />;
  const checks = [
    ["Basic details", !!(p.display_name && p.legal_name && p.gender && p.date_of_birth)],
    ["Home state and city", !!(p.home_state && p.home_city)],
    ["Current state, city and area", !!(p.current_state && p.current_city && p.current_area)],
    ["Height", !!p.height_cm],
    ["Languages & categories", p.languages.length > 0 && p.category_ids.length > 0],
    ["Experience", !!p.experience_level],
    ["Private rate", p.session_rate != null],
    ["Instagram username and followers", !!p.instagram.handle && p.instagram.followers_reported != null],
    [`${p.min_photos}–${p.max_photos} photos`, p.media.filter((m) => m.moderation_state !== "rejected").length >= p.min_photos],
    ["Publishing consent", p.publish_consent],
  ] as [string, boolean][];
  const pct = Math.round((checks.filter((c) => c[1]).length / checks.length) * 100);
  const featured = p.badges.find((b) => b.type === "featured");
  const verified = p.badges.find((b) => b.type === "verified");
  const canSubmit = ["draft", "changes_requested", "rejected"].includes(p.status);
  const needsDetails = p.detail_problems.length > 0;
  const needsPhoto = p.media.filter(m => m.moderation_state !== "rejected").length < p.min_photos;
  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-muted">Model ID {p.public_id}</p>
          <h1 className="mt-1 text-[38px]">Hi{p.display_name ? `, ${p.display_name}` : ""}</h1>
        </div>
        <div className="flex flex-wrap gap-2"><LinkButton href="/model/gigs">Find gigs</LinkButton>{!canSubmit && <LinkButton href="/model/preview" variant="outline">Preview profile</LinkButton>}</div>
      </div>

      <Card className="mt-6">
        <div className="flex flex-wrap items-center gap-3">
          <StatusPill tone={STATUS_TONE[p.status]}>{p.status_label}</StatusPill>
          {featured && <FeaturedBadge />}
          {verified && <VerifiedBadge />}
        </div>
        <p className="mt-3 text-[15.5px]">{STATUS_HELP[p.status]}</p>
        {p.review_message && ["changes_requested", "rejected"].includes(p.status) && <div className="mt-4"><Alert tone="warn"><strong>Note from the agency:</strong> {p.review_message}</Alert></div>}
        {p.pending_changes.length > 0 && <div className="mt-4"><Alert>Your recent edits ({p.pending_changes.join(", ").replace(/_/g, " ")}) are waiting for agency review. Your live profile shows the previous version until then.</Alert></div>}
        {canSubmit && (
          <div className="mt-5 flex flex-wrap gap-3">
            <LinkButton href={needsDetails ? "/model/profile" : needsPhoto ? "/model/photos" : "/model/preview"}>
              {needsDetails ? "Continue profile" : needsPhoto ? "Continue to photos" : "Preview profile"}
            </LinkButton>
          </div>
        )}
      </Card>

      <div className="mt-5 grid gap-5 md:grid-cols-2">
        <Card>
          <div className="flex items-baseline justify-between">
            <h2 className="text-xl">Profile completion</h2>
            <span className="font-display text-2xl font-bold">{pct}%</span>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-cloud"><div className="h-full rounded-full bg-studio" style={{ width: `${pct}%` }} /></div>
          <ul className="mt-4 grid grid-cols-2 gap-1.5 text-[14px]">
            {checks.map(([l, ok]) => <li key={l} className={ok ? "" : "text-muted"}><span aria-hidden className={ok ? "text-forest" : ""}>{ok ? "✓" : "○"}</span> {l}<span className="sr-only">{ok ? " complete" : " incomplete"}</span></li>)}
          </ul>
        </Card>
        <Card>
          <h2 className="text-xl">Featured status</h2>
          {featured ? (
            <p className="mt-2 text-[15px]">You're Featured{featured.expires_at ? ` until ${date(featured.expires_at)}` : ""}. Your profile shows the gold star and appears in the Featured section.</p>
          ) : (
            <>
              <p className="mt-2 text-[15px] text-muted">Complete an approved portfolio shoot with Filmed by Shrey to become eligible for a Featured profile.</p>
              <LinkButton href="/packages" variant="outline" size="sm" className="mt-4">See shoot packages</LinkButton>
            </>
          )}
        </Card>
        <Card>
          <h2 className="text-xl">Instagram reach</h2>
          <p className="mt-2 text-[15px]">
            {p.instagram.followers_approved != null ? <>Brands see <strong>{p.instagram.followers_approved.toLocaleString("en-IN")}</strong> followers.</> : "Not shown to brands yet."}
            {p.instagram.update_pending && " Your updated count is waiting for review."}
          </p>
          <Link href="/model/profile#instagram" className="mt-3 inline-block text-sm font-semibold underline">Update follower count</Link>
        </Card>
        <Card>
          <h2 className="text-xl">Requests &amp; bookings</h2>
          <p className="mt-2 text-[15px] text-muted">{reqs?.length ? `${reqs.length} portfolio shoot request${reqs.length > 1 ? "s" : ""}` : "No portfolio shoot requests"} · {bookings?.length ? `${bookings.length} booking${bookings.length > 1 ? "s" : ""}` : "no bookings yet"}</p>
          <div className="mt-3 flex gap-4 text-sm font-semibold"><Link href="/model/requests" className="underline">Shoot requests</Link><Link href="/model/bookings" className="underline">Bookings</Link></div>
        </Card>
      </div>
    </div>
  );
}
