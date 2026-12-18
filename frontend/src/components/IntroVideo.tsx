"use client";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { MyProfile } from "@/lib/model";
import { Button, Card, Checkbox } from "./ui";

type Intro = MyProfile["intro"];
const messages = {
  processing: "Compressing your video. You can leave this page and return later.",
  pending: "Ready for staff review. Only you and the review team can play it for now.",
  approved: "Approved. Signed-in brands can watch it on your live profile.",
  failed: "Processing failed. Try uploading a different MP4 or MOV.",
  rejected: "Staff requested a new introduction. Please replace this video.",
};

export default function IntroVideo({ profile }: { profile: MyProfile }) {
  const [video, setVideo] = useState<Intro>(profile.intro);
  const [choice, setChoice] = useState<{file: File; url: string} | null>(null);
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const processing = video?.state === "processing";
  const locked = !!video?.url && ["submitted", "under_review"].includes(profile.status);

  useEffect(() => () => { if (choice) URL.revokeObjectURL(choice.url); }, [choice]);
  useEffect(() => {
    if (!processing) return;
    let live = true;
    let id: ReturnType<typeof setTimeout>;
    async function check() {
      try {
        const result = await api<{ intro: Intro }>("/model/me/intro");
        if (!live) return;
        setVideo(result.intro);
        setError("");
        if (result.intro?.state !== "processing") return;
      } catch {
        if (!live) return;
        setError("Could not check progress. Retrying…");
      }
      id = setTimeout(check, 5000);
    }
    id = setTimeout(check, 2500);
    return () => { live = false; clearTimeout(id); };
  }, [processing]);

  function pick(file?: File) {
    if (!file) return;
    setError("");
    setChoice(null);
    setConsent(false);
    if (!/\.(mp4|mov)$/i.test(file.name) || file.size > 50 * 1024 ** 2) {
      setError("Choose one MP4 or MOV file up to 50 MB.");
      return;
    }
    setChoice({file, url: URL.createObjectURL(file)});
  }

  async function save(remove = false) {
    if (remove && !window.confirm("Delete your intro video? You’ll need a new one to submit your profile.")) return;
    setBusy(true);
    setError("");
    try {
      if (remove) {
        await api("/model/me/intro", {method: "DELETE"});
        setVideo(null);
      } else if (choice && consent) {
        const form = new FormData();
        form.append("file", choice.file);
        form.append("consent", "true");
        const result = await api<{intro: Intro}>("/model/me/intro", {form});
        setVideo(result.intro);
        setChoice(null);
        setConsent(false);
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save your video. Please try again.");
    } finally { setBusy(false); }
  }

  const url = choice?.url || video?.url;
  return (
    <Card className="mt-6">
      <div className="flex items-center gap-3">
        <h2 className="text-xl">Intro video</h2>
        <span className="rounded-full bg-blush px-3 py-1 text-xs font-semibold text-studio">Required</span>
      </div>
      <p className="mt-2 text-sm text-muted">Upload one MP4 or MOV up to 60 seconds and 50 MB. Introduce yourself and your experience without sharing personal contact details. We compress it to 720p.</p>
      {url && <video key={url} className="mt-4 max-h-80 w-full rounded-2xl bg-ink" controls playsInline preload="metadata" src={url}
        onLoadedMetadata={e => {
          if (choice && e.currentTarget.duration > 60) {
            setChoice(null);
            setError("This video is over 60 seconds. Shorten it before uploading.");
          }
        }} />}
      {choice ? <p className="mt-3 break-all text-sm">{choice.file.name} · {(choice.file.size / 1024 ** 2).toFixed(1)} MB</p> :
        video && <p role="status" className="mt-3 text-sm font-medium">{messages[video.state]}</p>}
      {choice && <div className="mt-4"><Checkbox label="I have permission to share this video with the agency and, after approval, with signed-in brands." checked={consent} onChange={setConsent} /></div>}
      <input ref={input} hidden type="file" accept=".mov,.mp4,video/mp4,video/quicktime" onChange={e => { pick(e.target.files?.[0]); e.target.value = ""; }} />
      {error && <p className="mt-3 text-sm text-studio" role="alert">{error}</p>}
      {!processing && !locked && <div className="mt-4 flex flex-wrap gap-3">
        {choice ? <>
          <Button busy={busy} disabled={!consent} onClick={() => save()}>{video ? "Upload replacement" : "Upload intro"}</Button>
          <Button variant="outline" disabled={busy} onClick={() => setChoice(null)}>Cancel</Button>
        </> : <>
          <Button variant="outline" disabled={busy} onClick={() => input.current?.click()}>{video ? "Replace video" : "Choose intro video"}</Button>
          {video && ["draft", "changes_requested", "rejected"].includes(profile.status) &&
            <Button variant="ghost" disabled={busy} onClick={() => save(true)}>Delete video</Button>}
        </>}
      </div>}
      {choice && video && <p className="mt-3 text-sm text-muted">Uploading replaces your current intro. Brands will see the new video only after staff approval.</p>}
    </Card>
  );
}
