"use client";
import { useEffect, useRef, useState } from "react";
import type { Package } from "./Packages";
import type { PortfolioData } from "./Portfolio";
import { api } from "@/lib/api";

export type Tool = { op: "page" | "category" | "package" | "upload"; pkg?: Package; category?: number };

export default function PortfolioTools({tool, data, update, close}: {
  tool: Tool; data: PortfolioData; update: (d: PortfolioData) => void; close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [progress, status] = useState("");
  const [retry, setRetry] = useState<File[]>([]);
  const [count, setCount] = useState(0);
  const [error, fail] = useState("");
  const { op, pkg: p } = tool;
  const cat = data.categories.find(c => c.id === tool.category);
  const heading = op === "upload" ? "Add photos" : op === "page" ? "Edit page" : op === "category" ? (cat ? "Rename section" : "Add section") : (p ? "Edit package" : "Add package");
  useEffect(() => { ref.current?.showModal(); }, []);
  async function submit(form: HTMLFormElement) {
    const values = new FormData(form);
    status("Saving…");
    fail("");
    try {
      if (op === "upload") {
        const files = retry.length ? retry : values.getAll("photos") as File[];
        const failed: File[] = [];
        const reasons: string[] = [];
        const size = 2 * 1024 * 1024;
        for (const [i, file] of files.entries()) {
          try {
            if (!file.size) throw new Error("Choose a non-empty image.");
            const key = crypto.randomUUID();
            for (let start = 0; start < file.size; start += size) {
              const last = start + size >= file.size;
              status("Photo " + (i+1) + " of " + files.length + " · " + (last ? "Finishing…" : Math.floor(start/file.size*100) + "%"));
              const chunk = new FormData();
              chunk.set("op", op);
              chunk.set("category", String(values.get("category")));
              chunk.set("upload", key);
              chunk.set("offset", String(start));
              chunk.set("last", last ? "yes" : "no");
              chunk.set("rights", String(values.get("rights")));
              chunk.set("file", file.slice(start, start + size), "part");
              const result = await api("/portfolio-editor", {form: chunk});
              if (last) update(result);
            }
          } catch (err) {
            failed.push(file);
            reasons.push(file.name + " — " + (err instanceof Error ? err.message : "Upload interrupted."));
          }
        }
        if (failed.length) {
          setRetry(failed);
          status("");
          fail((files.length - failed.length) + " of " + files.length + " uploaded. Check these files before retrying.\n" + reasons.join("\n"));
          return;
        }
      } else {
        const body = { ...Object.fromEntries(values), op, id: p?.id ?? cat?.id };
        update(await api("/portfolio-editor", {body}));
      }
      close();
    } catch (e) {
      status("");
      fail(e instanceof Error ? e.message : "Could not save. Try again.");
    }
  }
  return <dialog ref={ref} aria-label={heading} onCancel={e => progress ? e.preventDefault() : close()}
    className="m-auto max-h-[90dvh] w-[min(540px,94vw)] rounded-3xl bg-white p-6 text-ink shadow-xl backdrop:bg-black/60">
    <h2 className="mb-5 text-3xl">{heading}</h2>
    <form onSubmit={e => {e.preventDefault(); submit(e.currentTarget);}}>
      <fieldset disabled={!!progress} className="grid gap-4 text-sm [&_label]:grid [&_label]:gap-1 [&_input]:rounded-lg [&_input]:border [&_input]:border-line [&_input]:p-2 [&_textarea]:rounded-lg [&_textarea]:border [&_textarea]:border-line [&_textarea]:p-2 [&_select]:rounded-lg [&_select]:border [&_select]:border-line [&_select]:p-2">
        {op === "page" && <>
          <label>Headline<input name="title" defaultValue={data.page.title} required /></label>
          <label>Introduction<textarea name="introduction" defaultValue={data.page.introduction} /></label>
          <label>Gallery heading<input name="gallery_title" defaultValue={data.page.gallery_title} required /></label>
        </>}
        {op === "category" && <label>Section name<input required name="name" defaultValue={cat?.name} maxLength={80} /></label>}
        {op === "upload" && <>
          <label>Section<select name="category" defaultValue={cat?.id} required>
            {!cat && <option value="">Choose a section</option>}
            {data.categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
          </select></label>
          <label>JPEG, PNG or WebP<input type="file" name="photos" accept="image/jpeg,image/png,image/webp" multiple required onChange={event => {
            setCount(event.target.files?.length || 0);
            setRetry([]);
            fail("");
          }} /></label>
          {count > 0 && !retry.length && <p>{count} selected. Keep this tab open until uploads finish.</p>}
          <div><input type="checkbox" id="rights" name="rights" value="yes" required /> <label htmlFor="rights" className="!inline">I have permission to publish these photos, including guardian consent for minors.</label></div>
        </>}
        {op === "package" && <>
          <label>Package name<input name="name" required defaultValue={p?.name} /></label>
          <div className="grid grid-cols-2 gap-3">
            <label>Number<input name="number" maxLength={4} required defaultValue={p?.number ?? String(data.results.length+1).padStart(2,"0")} /></label>
            <label>Price (₹)<input name="price_paise" type="number" min="0" step=".01" required defaultValue={p ? p.price_paise/100 : ""} /></label>
            <label>Edited photos<input name="edited_photos" type="number" min="0" required defaultValue={p?.edited_photos ?? 0} /></label>
            <label>Reels<input name="reels" type="number" min="0" required defaultValue={p?.reels ?? 0} /></label>
          </div>
          <label>Description<textarea name="summary" maxLength={200} defaultValue={p?.summary} /></label>
          <label>Included · one per line<textarea name="inclusions" defaultValue={p?.inclusions.join("\n")} /></label>
          <label>Excluded · one per line<textarea name="exclusions" defaultValue={p?.exclusions.join("\n")} /></label>
          <label>Makeup<select name="makeup" defaultValue={p?.makeup}><option value="not_included">Not included</option><option value="included">Included</option></select></label>
          <label className="!flex"><input type="checkbox" name="dress_jewellery" defaultChecked={p?.dress_jewellery} /> Dress and jewellery included</label>
          <label className="!flex"><input type="checkbox" name="is_highlighted" defaultChecked={p?.is_highlighted} /> Popular</label>
          <label>Terms<textarea name="terms" defaultValue={p?.terms} /></label>
        </>}
      </fieldset>
      {error && <p className="mt-4 whitespace-pre-line text-studio" role="alert">{error}</p>}
      <div className="mt-6 flex items-center justify-end gap-4 text-sm font-semibold">
        <button type="button" disabled={!!progress} onClick={close}>Cancel</button>
        <button disabled={!!progress} className="rounded-full bg-studio px-5 py-3 text-white">{progress || (op==="upload" ? (retry.length ? "Retry failed (" + retry.length + ")" : "Upload photos") : "Save changes")}</button>
      </div>
    </form>
  </dialog>;
}
