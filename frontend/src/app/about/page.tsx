import { serverGet } from "@/lib/api";
import type { Site } from "@/lib/session";
import Link from "next/link";

export const metadata = { title: "About the agency" };

export default async function About() {
  const site = await serverGet<Site>("/site");
  const name = site?.agency_name || "The agency";
  return (
    <div className="mx-auto max-w-[900px] px-5 pt-12">
      <h1 className="text-[42px] sm:text-[56px]">About {name}</h1>
      <div className="mt-8 space-y-5 text-[17px] leading-relaxed">
        <p>{name} is a managed modeling and casting agency for brands, advertising agencies and production houses across India. We help companies find the right talent and we look after every booking from first enquiry to final settlement.</p>
        <p>Models manage their own profiles, photos, work locations and private rates. Our team reviews every profile before it goes live and keeps each model's contact details and social accounts private.</p>
        <p>Our portfolio photography partner is <strong>{site?.photography_partner || "Filmed by Shrey"}</strong>. Models who complete an approved portfolio shoot can become eligible for a Featured profile.</p>
      </div>
      <div className="mt-10 flex flex-wrap gap-3">
        <Link href="/contact" className="inline-flex h-11 items-center rounded-full border border-ink/20 px-6 text-sm font-semibold">Contact us</Link>
      </div>
    </div>
  );
}
