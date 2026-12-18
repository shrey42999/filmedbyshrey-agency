"use client";
import Link from "next/link";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { date, plural } from "@/lib/format";
import { useApi, useSession } from "@/lib/session";
import { Button, Input, Textarea, Spinner, Empty } from "./ui";

type Gig = {
  id: string; brand: string; title: string; city: string; budget: string; requirements: string;
  deadline: string; shoot_date: string; is_open: boolean; applied?: boolean; applicants?: string[];
};

function Brief({ busy, cancel, publish }: {
  busy: boolean; cancel: () => void; publish: (data: FormData) => void;
}) {
  const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata" }).format(new Date());
  const [shoot, setShoot] = useState("");
  return (
    <form className="mt-6 grid gap-5 rounded-3xl border border-line p-5 text-sm font-medium sm:grid-cols-2 sm:p-8"
      onSubmit={e => { e.preventDefault(); publish(new FormData(e.currentTarget)); }}>
      <label className="sm:col-span-2">Gig title
        <Input name="title" className="mt-2" required maxLength={100} placeholder="Summer collection lookbook" />
      </label>
      <label>City or location<Input name="city" className="mt-2" required maxLength={80} placeholder="Bengaluru" /></label>
      <label>Pay per model<Input name="budget" className="mt-2" required maxLength={80} placeholder="₹12,000 per day" /></label>
      <label>Shoot date<Input type="date" className="mt-2" name="shoot_date" min={today} required value={shoot} onChange={e => setShoot(e.target.value)} /></label>
      <label>Apply by (IST)<Input type="date" className="mt-2" name="deadline" min={today} max={shoot || undefined} required /></label>
      <label className="sm:col-span-2">Requirements
        <Textarea name="requirements" className="mt-2" required maxLength={2000} rows={5}
          placeholder="Describe the roles, experience, hours, deliverables and where the images will be used." />
      </label>
      <p className="font-normal text-muted sm:col-span-2">Models will see your brand name and brief immediately. Leave out contact details and links. The agency coordinates bookings.</p>
      <div className="flex gap-2 sm:col-span-2"><Button busy={busy}>Publish gig</Button><Button disabled={busy} type="button" variant="outline" onClick={cancel}>Cancel</Button></div>
    </form>
  );
}

export default function GigBoard({ brand = false, create = false }: { brand?: boolean; create?: boolean }) {
  const path = brand ? "/client/gigs" : "/model/gigs";
  const { data, loading, error, reload } = useApi<Gig[]>(path);
  const { me } = useSession();
  const [editing, setEditing] = useState(create);
  const [secondary, setSecondary] = useState(false);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [query, setQuery] = useState("");
  const [failure, setFailure] = useState("");
  const [closing, setClosing] = useState("");
  const gigs = data || [];
  const matches = gigs.filter(g => (secondary ? (brand ? !g.is_open : g.applied) : g.is_open) &&
    [g.title, g.brand, g.city, g.requirements].some(v => v.toLowerCase().includes(query.trim().toLowerCase())));
  async function submit(id?: string, form?: FormData) {
    setBusy(id || "create");
    setFailure("");
    setMessage("");
    try {
      await api(id ? path + "/" + id + (brand ? "/close" : "/apply") : path,
        { method: "POST", body: form ? Object.fromEntries(form) : {} });
      setMessage(!id ? "Gig published." : brand ? "Gig closed. You can still review applicants under Closed." : "Application submitted. Track it in My applications.");
      setClosing("");
      setEditing(false);
      if (!id) { setSecondary(false); setQuery(""); }
      await reload();
    } catch (e) {
      setFailure(e instanceof ApiError ? e.messages().join(" ") : "Could not save. Please try again.");
    } finally { setBusy(""); }
  }
  return (
    <section className="min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[36px]">{editing ? "Post a gig" : brand ? "My gigs" : "Find gigs"}</h1>
          {!editing && <p className="mt-1 text-muted">{brand ? "Post your requirements and review applications from approved models." : "Explore casting calls and apply with your profile."}</p>}
        </div>
        {brand && !editing && <Button onClick={() => { setEditing(true); setMessage(""); setFailure(""); }}>+ Post a gig</Button>}
      </div>
      {!brand && me?.model?.status !== "approved" && <p className="mt-5 rounded-2xl bg-blush p-4 text-sm">
        You can apply now. Brands see your application only while your profile is live. <Link className="font-semibold underline" href="/model/dashboard">Check profile status</Link>
      </p>}
      {message && <p role="status" className="mt-4 rounded-xl bg-forest p-4 text-sm text-white">{message}</p>}
      {editing ? <Brief busy={!!busy} cancel={() => { setEditing(false); setFailure(""); }} publish={form => submit(undefined, form)} /> :
        <>
          <div className="my-6 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
            <div className="flex gap-1 rounded-full bg-cloud p-1">
              {["Open gigs", brand ? "Closed" : "My applications"].map((label, i) =>
                <button key={label} aria-pressed={secondary === !!i} onClick={() => { setSecondary(!!i); setClosing(""); setMessage(""); setQuery(""); }}
                  className={"rounded-full px-4 py-2 text-sm font-semibold " + (secondary === !!i ? "bg-ink text-white" : "text-muted")}>{label}</button>)}
            </div>
            <div className="w-full sm:w-64"><Input type="search" aria-label="Search gigs" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search title, brand or city" /></div>
          </div>
          {loading ? <Spinner /> : error ? <Button onClick={reload}>Retry loading gigs</Button> :
            !matches.length ? <Empty title={query ? "No matching gigs" : secondary ? (brand ? "No closed gigs" : "No applications yet") : "No open gigs yet"}>
              {query ? "Try another city or title." : brand ? "Your casting calls and applicants will appear here." : "Open a casting call that fits your experience and apply with your profile."}
            </Empty> :
            <div className="space-y-5">{matches.map(g => (
              <article key={g.id} className="rounded-3xl border border-line bg-white p-5 [overflow-wrap:anywhere] sm:p-7">
                <div className="flex items-start justify-between gap-2">
                  <div><p className="text-sm font-semibold text-studio">{g.brand}</p><h2 className="mt-1 text-2xl">{g.title}</h2></div>
                  <span className="shrink-0 rounded-full bg-cloud px-3 py-1 text-xs font-semibold">{g.is_open ? "Open" : "Closed"}</span>
                </div>
                <dl className="my-5 grid grid-cols-2 gap-4 rounded-2xl bg-cloud p-4 text-sm lg:grid-cols-4">
                  {[["Location", g.city], ["Pay", g.budget], ["Shoot date", date(g.shoot_date)], ["Apply by", date(g.deadline)]].map(([key, value]) =>
                    <div key={key}><dt className="text-xs text-muted">{key}</dt><dd className="mt-1 font-semibold">{value}</dd></div>)}
                </dl>
                <h3 className="text-sm font-semibold">Requirements</h3>
                <p className="mt-2 whitespace-pre-wrap text-[15px] leading-relaxed">{g.requirements}</p>
                <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
                  {brand ? <>
                    <div><p className="text-sm font-semibold">{plural(g.applicants?.length || 0, "applicant")}</p>
                      <div className="flex flex-wrap gap-2">{g.applicants?.map(id =>
                        <Link key={id} className="mt-2 rounded-full bg-blush px-3 py-2 text-sm font-semibold text-studio" href={"/talent/" + id}>{id} ↗</Link>)}</div>
                    </div>
                    {g.is_open && (closing === g.id ? <div className="flex flex-wrap gap-2">
                      <Button size="sm" busy={busy === g.id} disabled={!!busy} onClick={() => submit(g.id)}>Confirm close</Button>
                      <Button size="sm" variant="outline" onClick={() => setClosing("")}>Cancel</Button>
                    </div> : <Button variant="outline" size="sm" onClick={() => setClosing(g.id)}>Close gig</Button>)}
                  </> : g.applied ? <span className="font-semibold text-forest">✓ Applied</span> :
                    <><Link href="/model/preview" className="text-sm font-semibold underline">Preview my profile</Link>
                    <Button disabled={!!busy} busy={busy === g.id} onClick={() => submit(g.id)}>Apply with my profile</Button></>}
                </div>
              </article>
            ))}</div>}
        </>}
      {failure && <p role="alert" className="mt-4 rounded-xl bg-blush p-4 text-sm text-studio">{failure}</p>}
    </section>
  );
}
