"use client";

import { useRef, useState } from "react";
import { useApi, useSession } from "@/lib/session";
import { Spinner } from "@/components/ui";
import { PackageGrid, Package } from "@/components/Packages";

import OrderHandle, { Move } from "./OrderHandle";
import PortfolioTools, { Tool } from "./PortfolioTools";
import { api } from "@/lib/api";

type Category = {
  id: number;
  name: string;
  photos: { id: number; url: string; order: number }[];
};
export type PortfolioData = {
  results: Package[];
  categories: Category[];
  page: { title: string; introduction: string; gallery_title: string; gallery_intro: string };
};

function Gallery({ categories, page, edit, update, move }: Pick<PortfolioData, "categories" | "page"> & {
  move?: Move; edit?: (tool: Tool) => void; update: (data: PortfolioData) => void;
}) {
  const [selected, select] = useState<number | null>(null);
  const [index, setIndex] = useState<number | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const category = categories.find(c => c.id === selected);
  const [feedback, report] = useState("");
  const [busy, saving] = useState(false);
  const [drag, dragging] = useState<number | null>(null);
  const [target, hover] = useState<number | null>(null);
  const all = categories.flatMap(c => c.photos.map(photo => ({ ...photo, category: c.name, section: c.id })))
    .sort((a,b) => a.order - b.order || a.id - b.id);
  const photos = category ? all.filter(p => p.section === category.id) : all;

  async function save(body: object) {
    saving(true);
    report("Saving…");
    try {
      update(await api("/portfolio-editor", { body }));
      report("Saved");
    } catch (err) {
      report(err instanceof Error ? err.message : "Could not save.");
    } finally { saving(false); }
  }

  function reorder(from: number, to: number) {
    if (busy || from === to || to < 0 || to >= photos.length) return;
    const visible = photos.map(p => p.id);
    visible.splice(to, 0, visible.splice(from, 1)[0]);
    let i = 0;
    const ids = all.map(p => !category || category.id === p.section ? visible[i++] : p.id);
    save({op:"order", ids});
  }
  function hit(x: number, y: number) {
    const item = document.elementFromPoint(x,y)?.closest("[data-slot]");
    return item ? Number(item.getAttribute("data-slot")) : null;
  }
  const current = index === null ? undefined : photos[index];
  function advancePhoto(step: number) {
    setIndex(i => ((i ?? 0) + step + photos.length) % photos.length);
  }
  return (
    <section className="mx-auto max-w-[1240px] px-5 py-14 sm:py-20" id="work">
      <h2 className="text-[40px] sm:text-[52px]">{page.gallery_title}</h2>
      {edit && <div className="mt-5 flex flex-wrap items-center gap-3 text-sm font-semibold">
        <button className="rounded-full bg-studio px-5 py-2 text-white" onClick={() => edit({op:"upload", category:category?.id})}><span aria-hidden>＋ </span>Add photos</button>
        <button className="rounded-full border border-line px-4 py-2" onClick={() => edit({op:"category"})}>＋ Add section</button>
        {category && <button onClick={() => edit({op:"category",category:category.id})}>Rename section</button>}
        <span role="status">{feedback}</span>
      </div>}
      <div role="group" aria-label="Filter by shoot" className="my-7 flex flex-wrap gap-2">
        {[{id: null, name: "All"}, ...categories].map(c => (
          <span data-category={move ? c.id ?? undefined : undefined} key={c.id ?? "all"} className={`inline-flex items-center rounded-full border text-sm font-medium transition hover:border-ink ${selected === c.id ? "border-ink bg-ink text-white" : "border-line"}`}>
            {move && c.id !== null && <OrderHandle group="category" id={c.id} name={c.name} move={move} />}
            <button aria-pressed={selected === c.id}
              onClick={() => { select(c.id); setIndex(null); }}
              className="rounded-full px-4 py-2">
              {c.name}
            </button>
            {edit && c.id !== null && (
              <button aria-label={`Add photos to ${c.name}`} title={`Add photos to ${c.name}`}
                className="grid size-10 place-items-center rounded-r-full border-l border-line/50 text-xl hover:bg-studio hover:text-white"
                onClick={() => {
                  if (c.id === null) return;
                  select(c.id);
                  setIndex(null);
                  edit({op: "upload", category: c.id});
                }}>
                <span aria-hidden>+</span>
              </button>
            )}
          </span>
        ))}
      </div>
      {edit && photos.length > 1 && <p className="mb-4 text-sm text-muted">Drag the handle on a photo to move it. Changes save automatically.</p>}
      {photos.length === 0 && (edit ? (
        <button className="flex w-full flex-col items-center gap-3 rounded-2xl border-2 border-dashed border-line py-14 font-semibold hover:border-studio hover:bg-cloud"
          onClick={() => edit(categories.length ? {op: "upload", category: category?.id} : {op: "category"})}>
          <span aria-hidden className="grid size-12 place-items-center rounded-full bg-blush text-3xl text-studio">+</span>
          {category ? `Upload photos to ${category.name}` : categories.length ? "Upload photos" : "Add your first section"}
        </button>
      ) : <p className="border-t border-line py-8 text-muted">Photos coming soon.</p>)}
      <div className="grid grid-cols-2 gap-x-3 gap-y-6 sm:gap-x-5 lg:grid-cols-3">
        {photos.map((photo, i) => (
          <div key={photo.id} data-slot={i} className={"relative rounded-2xl " + (target===i ? "ring-4 ring-studio" : drag===i ? "opacity-50" : "")}>
          <button className="group block w-full text-left" onClick={() => { setIndex(i); dialog.current?.showModal(); }}>
            <span className="block overflow-hidden rounded-2xl bg-cloud">
              <img src={photo.url} loading="lazy" alt={photo.category}
                className="aspect-[4/5] w-full object-cover motion-safe:transition-transform motion-safe:duration-500 group-hover:scale-105" />
            </span>
          </button>
          {edit && <div className="absolute left-2 top-2 flex items-center rounded-full bg-white text-sm shadow-lg">
            <button aria-label="Drag to reorder" className="touch-none cursor-grab select-none px-3 py-2 text-xl" disabled={busy}
              onPointerDown={e=>{ e.currentTarget.setPointerCapture(e.pointerId); dragging(i); }}
              onPointerMove={e=>{
                if (drag!==i) return;
                hover(hit(e.clientX,e.clientY));
                if(e.clientY<110) window.scrollBy(0,-24);
                if(e.clientY>window.innerHeight-80) window.scrollBy(0,24);
              }}
              onPointerCancel={()=>{dragging(null);hover(null);}}
              onPointerUp={e=>{
                const drop=hit(e.clientX,e.clientY);
                if (drag===i && drop!==null) reorder(i,drop);
                dragging(null); hover(null);
              }}>⠿</button>
            <button className="p-2" aria-label="Move earlier" disabled={!i || busy} onClick={()=>reorder(i,i-1)}>←</button>
            <button className="p-2" aria-label="Move later" disabled={i===photos.length-1 || busy} onClick={()=>reorder(i,i+1)}>→</button>
            <button className="p-2 pr-3" aria-label="Hide photo" disabled={busy} onClick={()=>{if(confirm("Hide this photo from the public gallery?")) save({op:"hide",id:photo.id});}}>×</button>
          </div>}
          </div>
        ))}
      </div>
      <dialog onClose={() => setIndex(null)} ref={dialog} aria-label="Photo preview" className="m-auto max-w-[95vw] rounded-xl bg-ink text-white backdrop:bg-black/85"
        onKeyDown={e => { if (e.key === "ArrowLeft") advancePhoto(-1); if (e.key === "ArrowRight") advancePhoto(1); }}>
        {current && <img src={current.url} alt={current.category} className="mx-auto max-h-[75dvh] object-contain" />}
        <div className="flex flex-wrap items-center gap-4 p-4 text-sm">
          <span className="mr-auto">{index === null ? "" : (index+1) + " / " + photos.length}</span>
          {photos.length > 1 && <>
            <button onClick={() => advancePhoto(-1)}>Previous</button>
            <button onClick={() => advancePhoto(1)}>Next</button>
          </>}
          <button onClick={() => dialog.current?.close()} className="rounded-full bg-white px-4 py-2 text-ink">Close</button>
        </div>
      </dialog>
    </section>
  );
}

export default function Portfolio({editing = false}: {editing?: boolean}) {
  const { me, site } = useSession();
  const [tool, open] = useState<Tool | null>(null);
  const { data, loading, error, setData } = useApi<PortfolioData>(editing ? "/portfolio-editor" : "/packages");
  const [notice, show] = useState("");
  const pending = useRef(false);
  function move(group: "results" | "categories"): Move | undefined {
    if (!editing) return;
    return async (from, to) => {
      if (!data || pending.current) return;
      const ids = data[group].map(item => item.id);
      const start = ids.indexOf(from), end = ids.indexOf(to);
      if (start < 0 || end < 0 || start === end) return;
      ids.splice(end, 0, ids.splice(start, 1)[0]);
      pending.current = true;
      show("Saving order…");
      try {
        const op = group === "results" ? "package_order" : "category_order";
        setData(await api<PortfolioData>("/portfolio-editor", {body:{op, ids}}));
        show("Order saved");
      } catch (err) {
        show(err instanceof Error ? err.message : "Could not save order.");
      } finally {
        pending.current = false;
      }
    };
  }
  if (editing && error) return <div className="mx-auto max-w-lg py-24 text-center"><a className="underline" href="/staff/login/?next=/portfolio-editor">Sign in with a portfolio administrator account</a></div>;
  if (loading) return <Spinner />;
  if (error || !data?.page) return <p role="alert" className="p-8">Could not load the portfolio. Please refresh.</p>;
  return (
    <>
      {editing && <div className="flex flex-wrap items-center justify-center gap-5 bg-ink px-4 py-3 text-sm font-semibold text-white">
        <a href="/staff/">← Admin</a>
        <button onClick={()=>open({op:"page"})}>Edit page</button>
        <button onClick={()=>open({op:"package"})}>＋ Add package</button>
        <a href="/packages" target="_blank" rel="noopener">View public page ↗</a>
      </div>}
      {editing && notice && <button role="status" onClick={()=>show("")} className="fixed bottom-5 right-5 z-50 rounded-full bg-ink px-5 py-3 text-sm text-white shadow-lg">{notice} ×</button>}
      <section className="bg-forest text-white">
        <div className="mx-auto max-w-[1240px] px-5 py-14">
          <p className="text-sm font-semibold text-gold">{site?.agency_name}</p>
          <h1 className="mt-3 max-w-3xl text-[40px] sm:text-[56px]">{data.page.title}</h1>
          <p className="mt-4 max-w-2xl whitespace-pre-line text-[17px] text-white/80">{data.page.introduction}</p>
          <a href="#work" className="mt-5 inline-block text-sm underline underline-offset-4">{data.page.gallery_title} ↓</a>
          {editing && <p className="mt-6 text-sm text-white/80">Drag ⠿ to reorder packages or gallery sections. Changes save automatically.</p>}
          <div className="mt-9">
            {data.results.length ? <PackageGrid move={move("results")} packages={data.results} tone="dark" edit={editing ? pkg=>open({op:"package",pkg}) : undefined} cta={me?.role === "model" && !me.assisted} /> : <p>Packages coming soon.</p>}
          </div>
        </div>
      </section>
      <Gallery move={move("categories")} categories={data.categories} page={data.page} edit={editing ? open : undefined} update={setData} />
      {editing && tool && <PortfolioTools tool={tool} data={data} update={setData} close={()=>open(null)} />}
    </>
  );
}
