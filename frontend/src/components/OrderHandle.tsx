"use client";

import { useRef } from "react";

export type Move = (from: number, to: number) => void;

export default function OrderHandle({group, id, name, move}: {
  group: "package" | "category"; id: number; name: string; move: Move;
}) {
  const target = useRef<HTMLElement | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const attr = "data-" + group;
  function highlight(x: number, y: number) {
    const next = document.elementFromPoint(x, y)?.closest<HTMLElement>("[" + attr + "]") ?? null;
    if (next === target.current) return;
    target.current?.classList.remove("outline-4", "outline-gold");
    target.current = next;
    next?.classList.add("outline-4", "outline-gold");
  }
  function clear() {
    window.clearInterval(timer.current);
    target.current?.classList.remove("outline-4", "outline-gold");
    target.current = null;
  }
  return (
    <button type="button" title="Drag to reorder or use arrow keys" aria-label={"Reorder " + name}
      className="grid size-10 shrink-0 touch-none select-none place-items-center rounded-full text-2xl leading-none opacity-80 hover:bg-blush hover:text-ink hover:opacity-100 cursor-grab active:cursor-grabbing"
      onKeyDown={e => {
        const delta = ["ArrowUp","ArrowLeft"].includes(e.key) ? -1 : ["ArrowRight","ArrowDown"].includes(e.key) ? 1 : 0;
        if (!delta) return;
        e.preventDefault();
        const ids = Array.from(document.querySelectorAll("[" + attr + "]"), el => Number(el.getAttribute(attr)));
        const to = ids[ids.indexOf(id) + delta];
        if (to !== undefined) move(id, to);
      }}
      onPointerDown={e => {
        if (!e.isPrimary || e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={e => {
        if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
        const {clientX:x, clientY:y} = e;
        highlight(x,y);
        window.clearInterval(timer.current);
        const step = y < 110 ? -18 : y > window.innerHeight - 70 ? 18 : 0;
        if (step) timer.current = window.setInterval(() => {
          window.scrollBy(0,step);
          highlight(x,y);
        }, 25);
      }}
      onLostPointerCapture={clear}
      onPointerUp={e => {
        if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
        highlight(e.clientX, e.clientY);
        const to = target.current?.getAttribute(attr);
        clear();
        if (to && Number(to) !== id) move(id,Number(to));
      }}>⠿</button>
  );
}
