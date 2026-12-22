"use client";
import { useEffect, useRef, useState } from "react";
import IntroVideo from "@/components/IntroVideo";
import { api, accessAccount } from "@/lib/api";
import { useApi } from "@/lib/session";
import { MyMedia, MyProfile } from "@/lib/model";
import { Alert, Button, LinkButton, Card, Checkbox, Empty, Spinner, StatusPill } from "@/components/ui";

function csrf() {
  const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

function upload(files: File[], kind: string, onProgress: (p: number) => void): Promise<{ created: MyMedia[]; errors: { file: string; error: string }[] }> {
  return new Promise(async (resolve, reject) => {
    if (!csrf()) await fetch("/api/v1/auth/csrf", { credentials: "include" });
    const fd = new FormData();
    files.forEach((f) => fd.append("file", f));
    fd.append("consent", "true");
    fd.append("kind", kind);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/model/me/media");
    xhr.withCredentials = true;
    if (accessAccount()) xhr.setRequestHeader("X-Assist-Account", accessAccount());
    xhr.setRequestHeader("X-CSRFToken", csrf());
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let data: any = {};
      try { data = JSON.parse(xhr.responseText); } catch {}
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else if (data?.errors) resolve({ created: [], errors: data.errors });
      else reject(new Error(data?.detail || "Upload failed. Check your connection and try again."));
    };
    xhr.onerror = () => reject(new Error("Upload failed. Check your connection and try again."));
    xhr.send(fd);
  });
}

const KINDS = [["headshot", "Headshot"], ["full_length", "Full length"], ["look", "Additional look"]];

export default function Photos() {
  const { data: p, loading, reload } = useApi<MyProfile>("/model/me");
  const [media, setMedia] = useState<MyMedia[]>([]);
  const [queue, setQueue] = useState<{ file: File; url: string }[]>([]);
  const [kind, setKind] = useState("look");
  const [consent, setConsent] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { if (p) setMedia(p.media); }, [p]);
  useEffect(() => () => queue.forEach((q) => URL.revokeObjectURL(q.url)), [queue]);

  if (loading || !p) return <Spinner />;
  const usable = media.filter((m) => m.moderation_state !== "rejected").length;
  const keepLastPhoto = usable === 1 && ["submitted", "under_review", "approved", "hidden"].includes(p.status);
  const room = Math.max(0, p.max_photos - usable);

  function pick(list: FileList | null) {
    if (!list) return;
    const errs: string[] = [];
    const next: { file: File; url: string }[] = [];
    Array.from(list).forEach((f) => {
      if (!["image/jpeg", "image/png", "image/webp"].includes(f.type)) errs.push(`${f.name}: use JPEG, PNG or WebP.`);
      else if (f.size > p!.max_photo_mb * 1024 * 1024) errs.push(`${f.name}: larger than ${p!.max_photo_mb} MB.`);
      else next.push({ file: f, url: URL.createObjectURL(f) });
    });
    const merged = [...queue, ...next].slice(0, Math.max(0, room));
    if (queue.length + next.length > room) errs.push(`You can add ${room} more photo${room === 1 ? "" : "s"}.`);
    setQueue(merged);
    setErrors(errs);
  }

  async function send() {
    setErrors([]);
    setNotice("");
    setProgress(0);
    try {
      const res = await upload(queue.map((q) => q.file), kind, setProgress);
      setMedia((m) => [...m, ...res.created]);
      setErrors(res.errors.map((e) => `${e.file}: ${e.error}`));
      if (res.created.length) setNotice(`${res.created.length} photo${res.created.length > 1 ? "s" : ""} uploaded.`);
      setQueue([]);
      setConsent(false);
    } catch (e: any) {
      setErrors([e.message]);
    } finally {
      setProgress(null);
    }
  }

  async function setCover(id: string) {
    await api(`/model/me/media/${id}`, { method: "PATCH", body: { is_cover: true } });
    setMedia((m) => m.map((x) => ({ ...x, is_cover: x.id === id })));
  }
  async function remove(id: string) {
    if (!confirm("Delete this photo? This can't be undone.")) return;
    await api(`/model/me/media/${id}`, { method: "DELETE" });
    reload();
  }
  async function move(i: number, dir: -1 | 1) {
    const next = [...media];
    const j = i + dir;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    setMedia(next);
    await api("/model/me/media/reorder", { body: { ids: next.map((m) => m.id) } });
  }
  async function setKindFor(id: string, k: string) {
    await api(`/model/me/media/${id}`, { method: "PATCH", body: { kind: k } });
    setMedia((m) => m.map((x) => (x.id === id ? { ...x, kind: k } : x)));
  }

  if (p.detail_problems.length) return (
    <Card>
      <h1 className="text-2xl">Finish your profile details first</h1>
      <ul className="my-5 list-disc pl-5">{p.detail_problems.map(item => <li key={item}>{item}</li>)}</ul>
      <LinkButton href="/model/profile">Go to details</LinkButton>
    </Card>
  );

  return (
    <div>
      <p className="text-sm font-semibold text-studio">Step 2 of 3</p>
      <h1 className="text-[36px]">Photos &amp; video</h1>
      <IntroVideo profile={p} />
      <p className="mt-6 max-w-2xl text-muted">Upload {p.min_photos} to {p.max_photos} photos, up to {p.max_photo_mb} MB each. Start with a clear headshot. Photos appear as soon as your profile goes live. New photos on a live profile appear immediately.</p>

      <Card className="mt-6">
        <h2 className="text-xl">Add photos</h2>
        <ul className="mt-2 list-disc pl-5 text-[14px] text-muted">
          <li>No phone numbers, Instagram handles, watermarks or logos in the photo.</li>
          <li>Location data is removed from the published copy automatically.</li>
        </ul>
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files); }}
          className="backdrop-sweep mt-5 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed border-blush-deep px-6 py-10 text-center"
        >
          <p className="font-semibold">Drag photos here</p>
          <p className="text-sm text-muted">or</p>
          <Button type="button" variant="outline" size="sm" className="mt-2" onClick={() => input.current?.click()} disabled={room <= 0}>Choose files</Button>
          <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
          {room <= 0 && <p className="mt-2 text-sm text-studio">You've reached the {p.max_photos}-photo limit. You can upload again when you have fewer than {p.max_photos} photos.</p>}
        </div>
        {queue.length > 0 && (
          <div className="mt-5">
            <p className="text-sm font-semibold">Ready to upload ({queue.length})</p>
            <div className="mt-3 grid grid-cols-3 gap-3 sm:grid-cols-5">
              {queue.map((q, i) => (
                <div key={q.url} className="relative">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={q.url} alt={`Selected photo ${i + 1}`} className="aspect-[4/5] w-full rounded-xl object-cover" />
                  <button type="button" onClick={() => setQueue(queue.filter((x) => x !== q))} aria-label="Remove from upload" className="absolute right-1.5 top-1.5 h-7 w-7 rounded-full bg-white/95 text-sm shadow">×</button>
                </div>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <label className="text-sm">Type&nbsp;
                <select className="rounded-lg border border-line px-2 py-1.5 text-sm" value={kind} onChange={(e) => setKind(e.target.value)}>
                  {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              </label>
            </div>
            <div className="mt-4"><Checkbox checked={consent} onChange={setConsent} label="I own these photos (or have permission) and consent to the agency showing these photos to brands." /></div>
            <div className="mt-4 flex items-center gap-3">
              <Button onClick={send} disabled={!consent || progress !== null}>{progress !== null ? `Uploading ${progress}%` : `Upload ${queue.length} photo${queue.length > 1 ? "s" : ""}`}</Button>
              {progress !== null && <div className="h-2 w-40 overflow-hidden rounded-full bg-cloud"><div className="h-full bg-studio transition-all" style={{ width: `${progress}%` }} /></div>}
            </div>
          </div>
        )}
        {errors.length > 0 && <div className="mt-4"><Alert tone="error"><ul className="list-disc pl-4">{errors.map((e) => <li key={e}>{e}</li>)}</ul></Alert></div>}
        {notice && <div className="mt-4"><Alert tone="success">{notice}</Alert></div>}
      </Card>

      <h2 className="mt-10 text-2xl">Your gallery ({usable}/{p.max_photos})</h2>
      {media.length === 0 ? (
        <div className="mt-4"><Empty title="No photos yet">Your first photo will become your cover. You can change it anytime.</Empty></div>
      ) : (
        <ul className="mt-4 grid grid-cols-2 gap-5 sm:grid-cols-3 xl:grid-cols-4">
          {media.map((m, i) => (
            <li key={m.id} className="rounded-[var(--radius-card)] border border-line p-2.5">
              <div className="relative">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={m.thumb_url} alt={`Your photo ${i + 1}`} className={`aspect-[4/5] w-full rounded-2xl object-cover ${m.moderation_state === "rejected" ? "opacity-40" : ""}`} />
                <div className="absolute left-2 top-2 flex gap-1">
                  {m.is_cover && <StatusPill tone="info">Cover</StatusPill>}
                  {m.moderation_state === "rejected" && <StatusPill tone="bad">Rejected</StatusPill>}
                </div>
              </div>
              {m.rejection_reason && <p className="mt-2 text-[13px] text-studio">{m.rejection_reason}</p>}
              <select aria-label="Photo type" className="mt-2 w-full rounded-lg border border-line px-2 py-1.5 text-[13px]" value={m.kind} disabled={m.kind === "portfolio_shoot"} onChange={(e) => setKindFor(m.id, e.target.value)}>
                {[...KINDS, ...(m.kind === "portfolio_shoot" ? [["portfolio_shoot", "Filmed by Shrey shoot"]] : [])].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-[13px]">
                <div className="flex gap-1">
                  <button onClick={() => move(i, -1)} disabled={i === 0} aria-label="Move earlier" className="rounded-full px-2 py-1 hover:bg-cloud disabled:opacity-30">←</button>
                  <button onClick={() => move(i, 1)} disabled={i === media.length - 1} aria-label="Move later" className="rounded-full px-2 py-1 hover:bg-cloud disabled:opacity-30">→</button>
                </div>
                {!m.is_cover && m.moderation_state !== "rejected" && <button onClick={() => setCover(m.id)} className="font-semibold underline">Make cover</button>}
                <button type="button" onClick={() => remove(m.id)}
                  disabled={keepLastPhoto && m.moderation_state !== "rejected"}
                  className="mt-1 w-full rounded-full border border-studio px-2 py-2 font-semibold text-studio enabled:hover:bg-blush disabled:cursor-not-allowed disabled:border-line disabled:text-muted">
                  Delete photo
                </button>
                {keepLastPhoto && m.moderation_state !== "rejected" && <span>Upload another photo before deleting this one.</span>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="sticky bottom-0 z-10 mt-6 flex flex-wrap items-center gap-3 border-t border-line bg-white/95 py-4">
        <LinkButton href="/model/profile" variant="outline">Back to details</LinkButton>
        {usable >= p.min_photos && progress === null && !queue.length
          ? <LinkButton href="/model/preview">Preview profile →</LinkButton>
          : <p className="text-sm text-muted">{queue.length ? "Upload or remove your selected photos to continue." : "Upload at least one photo to preview your profile."}</p>}
      </div>
    </div>
  );
}
