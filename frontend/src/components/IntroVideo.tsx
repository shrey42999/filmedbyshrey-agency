"use client";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { MyProfile } from "@/lib/model";
import { Button, Card, Checkbox } from "./ui";

type Intro = MyProfile["intro"];
const stayOpen = "Please stay on this page until processing finishes. Don’t refresh the page or close this tab or browser.";
const unsupported = "This video format isn’t supported. Export it as an MP4 (H.264) or MOV.";
const tooLarge = "This video exceeds the 50 MB limit. Compress it or choose a smaller file.";

function videoError(e: unknown, remove: boolean) {
  if (e instanceof ApiError) {
    if (e.status === 413) return tooLarge;
    if (e.status === 415 || e.message.includes("single MP4 or MOV")) return unsupported;
    if (e.message.includes("60 seconds")) return "Trim your video to 60 seconds or less.";
    if (e.status < 500 && e.data?.detail) return e.message;
  }
  return remove ? "We couldn’t delete your video." : "Upload failed. Check your internet connection.";
}

function Support() {
  return <>Please try again or contact support at <a className="font-semibold underline" href="tel:+918085705849">8085705849</a>.</>;
}

const ready = "Your video is ready. Signed-in brands can watch it while your profile is live.";
const messages = {
  processing: `Processing your video. ${stayOpen}`,
  pending: ready,
  approved: ready,
  failed: "We couldn’t process your video. Try exporting it as an MP4 (H.264).",
  rejected: "Staff requested a new introduction. Please replace this video.",
};

export default function IntroVideo({ profile }: { profile: MyProfile }) {
  const [video, setVideo] = useState<Intro>(profile.intro);
  const [choice, setChoice] = useState<{file: File; url: string} | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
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
    setPreviewFailed(false);
    if (!/\.(mp4|mov)$/i.test(file.name)) return setError(unsupported);
    if (!file.size) return setError("This file is empty. Choose a video that plays on your device.");
    if (file.size > 50 * 1024 ** 2) return setError(tooLarge);
    setChoice({file, url: URL.createObjectURL(file)});
  }

  async function save(remove = false) {
    if (remove && !window.confirm("Delete your intro video?")) return;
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
      setError(videoError(e, remove));
    } finally { setBusy(false); }
  }

  const url = choice?.url || video?.url;
  return (
    <Card className="mt-6">
      <div className="flex items-center gap-3">
        <h2 className="text-xl">Intro video</h2>
        <span className="rounded-full bg-blush px-3 py-1 text-xs font-semibold text-studio">Optional</span>
      </div>
      <p className="mt-2 text-sm text-muted">Upload one MP4 or MOV up to 60 seconds and 50 MB. Introduce yourself and your experience without sharing personal contact details. We compress it to 720p.</p>
      {url && <video key={url} className="mt-4 max-h-80 w-full rounded-2xl bg-ink" controls playsInline preload="metadata" src={url}
        onError={() => { if (choice) setPreviewFailed(true); }}
        onLoadedMetadata={e => {
          if (choice && !busy && Number.isFinite(e.currentTarget.duration) && e.currentTarget.duration > 60) {
            setChoice(null);
            setError("This video is too long. Trim it to 60 seconds or less.");
          }
        }} />}
      {choice && previewFailed && !busy && !error && <p role="status" className="mt-3 text-sm">This browser can’t preview the video. You can still upload it for a format check.</p>}
      {busy && choice && <p role="status" className="mt-3 rounded-xl bg-blush p-3 text-sm font-semibold">Uploading your video. {stayOpen}</p>}
      {choice ? <p className="mt-3 break-all text-sm">{choice.file.name} · {(choice.file.size / 1024 ** 2).toFixed(1)} MB</p> :
        video && video.state !== "failed" && <p role="status" className={processing ? "mt-3 rounded-xl bg-blush p-3 text-sm font-semibold" : "mt-3 text-sm font-medium"}>{messages[video.state]}</p>}
      {choice && <div className="mt-4"><Checkbox label="I have permission to share this video with the agency and with signed-in brands while my profile is live." checked={consent} onChange={setConsent} /></div>}
      <input ref={input} hidden type="file" accept=".mov,.mp4,video/mp4,video/quicktime" onChange={e => { pick(e.target.files?.[0]); e.target.value = ""; }} />
      {(error || (!choice && video?.state === "failed")) && <p className="mt-3 text-sm text-studio" role="alert">
        {error || messages.failed} <Support />
      </p>}
      {!processing && <div className="mt-4 flex flex-wrap gap-3">
        {choice ? <>
          <Button busy={busy} disabled={!consent} onClick={() => save()}>{video ? "Upload replacement" : "Upload intro"}</Button>
          <Button variant="outline" disabled={busy} onClick={() => { setChoice(null); setError(""); }}>Cancel</Button>
        </> : <>
          {!locked && <Button variant="outline" disabled={busy} onClick={() => input.current?.click()}>{video ? "Replace video" : "Choose intro video"}</Button>}
          {video &&
            <button type="button" className="rounded-full border border-studio px-5 py-2 text-sm font-semibold text-studio hover:bg-blush disabled:opacity-50" disabled={busy} onClick={() => save(true)}>Delete video</button>}
        </>}
      </div>}
      {choice && video && <p className="mt-3 text-sm text-muted">Uploading replaces your current intro. If your profile is live, brands will see the replacement as soon as processing finishes.</p>}
    </Card>
  );
}
