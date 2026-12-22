"use client";
import { useSession } from "@/lib/session";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function PortalNav({ items }: { items: { href: string; label: string }[] }) {
  const path = usePathname();
  const { me } = useSession();
  if (me?.assisted) {
    items = items.filter(i => ["/model/profile", "/model/photos", "/model/preview", "/brand/company"].includes(i.href));
  }
  return (
    <nav aria-label="Account" className="-mx-5 mb-8 overflow-x-auto border-b border-line px-5 lg:mx-0 lg:mb-0 lg:border-0 lg:px-0">
      <ul className="flex gap-1 lg:flex-col">
        {items.map((i) => {
          const on = path === i.href || (i.href !== "/" && path.startsWith(i.href + "/"));
          return (
            <li key={i.href}>
              <Link href={i.href} aria-current={on ? "page" : undefined} className={`block whitespace-nowrap rounded-full px-4 py-2 text-[14.5px] font-medium lg:rounded-xl ${on ? "bg-ink text-white" : "hover:bg-cloud"}`}>
                {i.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
