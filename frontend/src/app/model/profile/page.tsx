"use client";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { api, ApiError } from "@/lib/api";
import { useApi, useCatalog, useSession } from "@/lib/session";
import { MyProfile, STATUS_TONE } from "@/lib/model";
import { LocationSelect } from "@/components/LocationSelect";
import { Alert, Button, Card, Checkbox, Chips, ErrorList, Field, Input, Select, Spinner, StatusPill, Textarea } from "@/components/ui";

const PROF = [["", "—"], ["basic", "Basic"], ["conversational", "Conversational"], ["fluent", "Fluent"], ["native", "Native"]];

function Editor() {
  const { data: p, setData, loading } = useApi<MyProfile>("/model/me");
  const catalog = useCatalog();
  const { refresh } = useSession();
  const sp = useSearchParams();
  const [f, setF] = useState<any>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [msg, setMsg] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [wl, setWl] = useState<{ state: number | null; city: number | null }>({ state: null, city: null });
  const [ig, setIg] = useState({ handle: "", url: "", followers: "" });
  const [igMsg, setIgMsg] = useState("");
  const [igErr, setIgErr] = useState<ApiError | null>(null);

  useEffect(() => {
    if (p && !f) {
      setF({ ...p, session_rate: p.session_rate ?? "", height_cm: p.height_cm ?? "", experience_years: p.experience_years ?? "", session_hours: p.session_hours ?? "" });
      setIg({ handle: p.instagram.handle, url: p.instagram.url, followers: p.instagram.followers_reported?.toString() ?? "" });
    }
  }, [p, f]);

  const locLabel = useMemo(() => {
    const m = new Map<number, string>();
    catalog?.states.forEach((s) => m.set(s.id, `Anywhere in ${s.name}`));
    catalog?.cities.forEach((c) => m.set(c.id, `${c.name}, ${catalog.states.find((s) => s.id === c.parent_id)?.name || ""}`));
    catalog?.areas.forEach((a) => m.set(a.id, a.name));
    return m;
  }, [catalog]);

  if (loading || !p || !f) return <Spinner />;
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e?.target ? (e.target.type === "checkbox" ? e.target.checked : e.target.value) : e });
  const fe = (k: string) => err?.field(k);
  const live = ["approved", "hidden", "suspended"].includes(p.status);
  const canSubmit = ["draft", "changes_requested", "rejected"].includes(p.status);

  async function save(e?: React.FormEvent) {
    e?.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg("");
    try {
      const num = (v: any) => (v === "" || v === null || v === undefined ? null : Number(v));
      const body = {
        display_name: f.display_name, gender: f.gender, gender_description: f.gender_description,
        current_state: f.current_state, current_city: f.current_city, home_state: f.home_state, home_city: f.home_city, home_area: f.home_area, travel_preference: f.travel_preference,
        experience_level: f.experience_level, experience_years: num(f.experience_years), experience_notes: f.experience_notes,
        height_cm: num(f.height_cm), measurements: f.measurements, show_measurements: f.show_measurements,
        appearance: f.appearance, show_appearance: f.show_appearance, bio: f.bio, skills: f.skills,
        availability_notes: f.availability_notes, available_from: f.available_from || null,
        legal_name: f.legal_name, ...(live ? {} : { date_of_birth: f.date_of_birth || null }),
        session_rate: num(f.session_rate), session_hours: num(f.session_hours),
        languages: f.languages, category_ids: f.category_ids, work_location_ids: f.work_location_ids, publish_consent: f.publish_consent,
      };
      const res = await api<MyProfile>("/model/me", { method: "PATCH", body });
      setData(res);
      setF({ ...f, ...{ pending_changes: res.pending_changes } });
      setMsg(res.saved_pending_review ? "Saved. Changes to your live profile will appear after agency review." : "Saved.");
      return true;
    } catch (x: any) {
      setErr(x);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!(await save())) return;
    setSubmitting(true);
    try {
      const res = await api<MyProfile>("/model/me/submit", { method: "POST" });
      setData(res);
      setF({ ...f, status: res.status });
      setMsg("Submitted for review. We'll email you when there's an update.");
      refresh();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (x: any) {
      setErr(x);
    } finally {
      setSubmitting(false);
    }
  }

  async function saveIg(e: React.FormEvent) {
    e.preventDefault();
    setIgErr(null);
    setIgMsg("");
    try {
      await api("/model/me/social", { method: "PATCH", body: { handle: ig.handle, url: ig.url, followers: ig.followers === "" ? null : Number(ig.followers.replace(/[, ]/g, "")) } });
      setIgMsg(live ? "Saved. Your new follower count will show after agency review." : "Saved.");
    } catch (x: any) {
      setIgErr(x);
    }
  }

  const addWl = () => {
    const id = wl.city || wl.state;
    if (id && !f.work_location_ids.includes(id)) setF({ ...f, work_location_ids: [...f.work_location_ids, id] });
    setWl({ state: null, city: null });
  };
  const langIds = f.languages.map((l: any) => l.id);

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[36px]">Profile details</h1>
        <StatusPill tone={STATUS_TONE[p.status]}>{p.status_label}</StatusPill>
      </div>
      {sp.get("welcome") && <div className="mt-4"><Alert tone="success">Welcome! Fill in your details, add {p.min_photos} to {p.max_photos} photos, then submit your profile for review.</Alert></div>}
      {p.review_message && ["changes_requested", "rejected"].includes(p.status) && <div className="mt-4"><Alert tone="warn"><strong>Note from the agency:</strong> {p.review_message}</Alert></div>}
      {live && <div className="mt-4"><Alert>Your profile is live. Changes to public details are reviewed by the agency before they appear. Rate and availability updates apply straight away.</Alert></div>}

      <form onSubmit={save} className="mt-6 space-y-5">
        <Card>
          <h2 className="text-xl">Basics</h2>
          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <Field label="Display name" id="dn" required error={fe("display_name")} hint="First name or alias. Shown to brands."><Input id="dn" maxLength={40} value={f.display_name} onChange={set("display_name")} /></Field>
            <Field label="Gender" id="gd" required error={fe("gender")}>
              <Select id="gd" value={f.gender} onChange={set("gender")}>
                <option value="">Choose</option><option value="female">Female</option><option value="male">Male</option><option value="non_binary">Non-binary</option><option value="self_described">Self-described</option><option value="prefer_not">Prefer not to say</option>
              </Select>
            </Field>
            {f.gender === "self_described" && <Field label="How do you describe your gender?" id="gdd"><Input id="gdd" maxLength={40} value={f.gender_description} onChange={set("gender_description")} /></Field>}
            <Field label="Date of birth" id="dob" required error={fe("date_of_birth")} hint={live ? "Contact the agency to correct this." : "Private. Brands only see your age."}>
              <Input id="dob" type="date" disabled={live} value={f.date_of_birth || ""} onChange={set("date_of_birth")} max={new Date().toISOString().slice(0, 10)} />
            </Field>
            <Field label="Full legal name" id="ln" hint="Private. Used for contracts only." error={fe("legal_name")}><Input id="ln" value={f.legal_name} onChange={set("legal_name")} /></Field>
          </div>
        </Card>

        <Card>
          <h2 className="text-xl">Where you're based and where you'll work</h2>
          <div className="mt-5 space-y-5">
            <Field label="Home location" id="hs" required error={fe("home_state") || fe("home_city") || fe("home_area")} hint="Brands see your city and area only — never your address.">
              <LocationSelect catalog={catalog} value={{ state: f.home_state, city: f.home_city, area: f.home_area }} onChange={(v) => setF({ ...f, home_state: v.state, home_city: v.city, home_area: v.area })} ids={{ state: "hs" }} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Current state" id="current-state" error={fe("current_state")}>
                <Select id="current-state" value={f.current_state ?? ""} onChange={e => setF({ ...f, current_state: Number(e.target.value) || null, current_city: null })}>
                  <option value="">Same as home</option>
                  {catalog?.states.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
              </Field>
              <Field label="Current city" id="current-city" error={fe("current_city")} hint="Brands see your current location when provided.">
                <Select id="current-city" required={!!f.current_state} disabled={!f.current_state} value={f.current_city ?? ""} onChange={e => setF({ ...f, current_city: Number(e.target.value) || null })}>
                  <option value="">{f.current_state ? "Choose a city" : "Same as home"}</option>
                  {catalog?.cities.filter(c => c.parent_id === f.current_state).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                </Select>
              </Field>
            </div>
            <Field label="Willingness to travel" id="tr">
              <Select id="tr" value={f.travel_preference} onChange={set("travel_preference")}>
                <option value="local">Local only</option><option value="selected">Selected cities</option><option value="state">Anywhere in my state(s)</option><option value="pan_india">Pan India</option>
              </Select>
            </Field>
            {f.travel_preference !== "pan_india" && (
              <Field label="Other places you'll work" id="wl" hint="Add cities, or a whole state. Your home city is included automatically." error={fe("work_location_ids")}>
                <div className="flex flex-wrap gap-2">
                  {f.work_location_ids.map((id: number) => (
                    <span key={id} className="inline-flex items-center gap-1.5 rounded-full bg-cloud px-3 py-1 text-[13.5px]">
                      {locLabel.get(id) || `#${id}`}
                      <button type="button" aria-label={`Remove ${locLabel.get(id)}`} onClick={() => setF({ ...f, work_location_ids: f.work_location_ids.filter((x: number) => x !== id) })} className="text-muted hover:text-ink">×</button>
                    </span>
                  ))}
                </div>
                <div className="mt-3 grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
                  <Select id="wl" aria-label="State" value={wl.state ?? ""} onChange={(e) => setWl({ state: e.target.value ? +e.target.value : null, city: null })}>
                    <option value="">State / UT</option>
                    {catalog?.states.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </Select>
                  <Select aria-label="City" value={wl.city ?? ""} disabled={!wl.state} onChange={(e) => setWl({ ...wl, city: e.target.value ? +e.target.value : null })}>
                    <option value="">Anywhere in this state</option>
                    {catalog?.cities.filter((c) => c.parent_id === wl.state).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </Select>
                  <Button type="button" variant="outline" onClick={addWl} disabled={!wl.state}>Add</Button>
                </div>
              </Field>
            )}
          </div>
        </Card>

        <Card>
          <h2 className="text-xl">Languages and work</h2>
          <div className="mt-5 space-y-5">
            <Field label="Languages you speak" id="lang" required error={fe("languages")}>
              <Chips label="Languages" options={(catalog?.languages || []).map((l) => ({ value: l.id, label: l.name }))} value={langIds} onChange={(ids) => setF({ ...f, languages: ids.map((id) => f.languages.find((l: any) => l.id === id) || { id, proficiency: "" }) })} />
            </Field>
            {f.languages.length > 0 && (
              <div className="grid gap-2 sm:grid-cols-2">
                {f.languages.map((l: any) => (
                  <label key={l.id} className="flex items-center justify-between gap-3 rounded-xl bg-cloud px-3 py-2 text-[14px]">
                    {catalog?.languages.find((x) => x.id === l.id)?.name}
                    <select aria-label="Proficiency" className="rounded-lg border border-line bg-white px-2 py-1 text-[13px]" value={l.proficiency} onChange={(e) => setF({ ...f, languages: f.languages.map((x: any) => (x.id === l.id ? { ...x, proficiency: e.target.value } : x)) })}>
                      {PROF.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
                    </select>
                  </label>
                ))}
              </div>
            )}
            <Field label="Work categories" id="cat" required error={fe("category_ids")}>
              <Chips label="Categories" options={(catalog?.categories || []).map((c) => ({ value: c.id, label: c.name }))} value={f.category_ids} onChange={(v) => setF({ ...f, category_ids: v })} />
            </Field>
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="Experience" id="ex" required error={fe("experience_level")}>
                <Select id="ex" value={f.experience_level} onChange={set("experience_level")}><option value="">Choose</option><option value="fresher">Fresher</option><option value="experienced">Experienced</option></Select>
              </Field>
              {f.experience_level === "experienced" && <Field label="Years of experience" id="ey"><Input id="ey" type="number" min={0} max={60} value={f.experience_years} onChange={set("experience_years")} /></Field>}
            </div>
            <Field label="Experience details (optional)" id="en" error={fe("experience_notes")} hint="Brands you've worked with, shows, campaigns. No contact details or links.">
              <Textarea id="en" rows={3} maxLength={1000} value={f.experience_notes} onChange={set("experience_notes")} />
            </Field>
          </div>
        </Card>

        <Card>
          <h2 className="text-xl">About you</h2>
          <div className="mt-5 space-y-5">
            <Field label="Bio" id="bio" error={fe("bio")} hint="A few lines about you. Don't include phone numbers, emails, links or social handles — they'll be rejected.">
              <Textarea id="bio" rows={4} maxLength={1200} value={f.bio} onChange={set("bio")} />
            </Field>
            <Field label="Skills (optional)" id="sk" error={fe("skills")} hint="e.g. Classical dance, swimming, horse riding"><Input id="sk" maxLength={300} value={f.skills} onChange={set("skills")} /></Field>
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="Height in cm (optional)" id="ht" error={fe("height_cm")}><Input id="ht" type="number" min={90} max={230} value={f.height_cm} onChange={set("height_cm")} /></Field>
              <Field label="Measurements (optional)" id="ms" hint="Include units, e.g. 32-26-35 in"><Input id="ms" maxLength={60} value={f.measurements} onChange={set("measurements")} /></Field>
            </div>
            <Checkbox checked={f.show_measurements} onChange={set("show_measurements")} label="Show my measurements to brands" />
            <Field label="Appearance (optional)" id="ap" hint="Self-described and entirely optional. Never used to rank profiles.">
              <Select id="ap" value={f.appearance} onChange={set("appearance")}>
                <option value="">Not specified</option><option value="fair">Fair</option><option value="wheatish">Wheatish</option><option value="medium">Medium</option><option value="dusky">Dusky</option><option value="dark">Dark</option><option value="prefer_not">Prefer not to say</option>
              </Select>
            </Field>
            {f.appearance && f.appearance !== "prefer_not" && <Checkbox checked={f.show_appearance} onChange={set("show_appearance")} label="Show this to brands" />}
          </div>
        </Card>

        <Card>
          <h2 className="text-xl">Rate and availability</h2>
          <p className="mt-1 text-[14px] text-muted">Your rate is private. The agency uses it to prepare quotations.</p>
          <div className="mt-5 grid gap-5 sm:grid-cols-3">
            <Field label="Expected rate per session (₹, in rupees)" id="rt" required error={fe("session_rate")}><Input id="rt" type="number" min={0} step={1} value={f.session_rate} onChange={set("session_rate")} /></Field>
            <Field label="Session length (hours)" id="sh"><Input id="sh" type="number" min={1} max={24} value={f.session_hours} onChange={set("session_hours")} /></Field>
            <Field label="Available from" id="af"><Input id="af" type="date" value={f.available_from || ""} onChange={set("available_from")} /></Field>
          </div>
          <div className="mt-5"><Field label="Availability notes" id="an" error={fe("availability_notes")} hint="e.g. Weekends only in December"><Input id="an" maxLength={300} value={f.availability_notes} onChange={set("availability_notes")} /></Field></div>
        </Card>

        <Card>
          <h2 className="text-xl">Consent</h2>
          <div className="mt-4">
            <Checkbox checked={f.publish_consent} onChange={set("publish_consent")} label="I consent to the agency showing my approved profile details, photos and intro video to authorised brand accounts." hint="You can withdraw consent at any time — your profile will be hidden immediately." />
          </div>
        </Card>

        <div className="sticky bottom-0 z-10 -mx-5 border-t border-line bg-white/95 px-5 py-4 backdrop-blur sm:mx-0 sm:rounded-2xl sm:border">
          <div className="space-y-3">
            <ErrorList error={err} />
            {msg && <Alert tone="success">{msg}</Alert>}
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" variant={canSubmit ? "outline" : "primary"} busy={busy}>Save changes</Button>
              {canSubmit && <Button type="button" onClick={submit} busy={submitting}>Save and submit for review</Button>}
              {canSubmit && p.submission_problems.length > 0 && <span className="text-[13px] text-muted">Still needed: {p.submission_problems.length} item{p.submission_problems.length > 1 ? "s" : ""}. <Link href="/model/dashboard" className="underline">See checklist</Link></span>}
            </div>
          </div>
        </div>
      </form>

      <form id="instagram" onSubmit={saveIg} className="mt-8 scroll-mt-24">
        <Card>
          <h2 className="text-xl">Instagram reach</h2>
          <p className="mt-1 text-[14px] text-muted">Your handle and link are private — brands only see the follower count after the agency reviews it.</p>
          <div className="mt-5 grid gap-5 sm:grid-cols-3">
            <Field label="Username" id="igh" error={igErr?.field("handle")}><Input id="igh" placeholder="yourname" value={ig.handle} onChange={(e) => setIg({ ...ig, handle: e.target.value })} /></Field>
            <Field label="Profile link" id="igu" error={igErr?.field("url")}><Input id="igu" type="url" placeholder="https://instagram.com/…" value={ig.url} onChange={(e) => setIg({ ...ig, url: e.target.value })} /></Field>
            <Field label="Followers (exact number)" id="igf" error={igErr?.field("followers")} hint="e.g. 125000 for 125K"><Input id="igf" inputMode="numeric" value={ig.followers} onChange={(e) => setIg({ ...ig, followers: e.target.value })} /></Field>
          </div>
          {p.instagram.followers_approved != null && <p className="mt-4 text-[14px]">Brands currently see <strong>{p.instagram.followers_approved.toLocaleString("en-IN")}</strong> followers ({p.instagram.followers_status.replace("_", " ")}).</p>}
          <div className="mt-5 flex items-center gap-3"><Button type="submit" variant="outline">Save Instagram details</Button>{igMsg && <span className="text-sm text-forest">{igMsg}</span>}</div>
        </Card>
      </form>
    </div>
  );
}

export default function Page() {
  return <Suspense><Editor /></Suspense>;
}
