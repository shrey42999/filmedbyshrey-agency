import Link from "next/link";

export const metadata = { title: "How it works" };

const BRAND = [
  ["Create a brand account", "Register your company. Full profiles and enquiries are available to signed-in brands."],
  ["Search and shortlist", "Filter by work city, language, category, age, height and minimum Instagram followers."],
  ["Post a gig", "Share a brief, budget, shoot date and application deadline. Review approved applicants in My gigs."],
  ["Send an enquiry", "Add dates, location, usage, logistics and budget. You can include several models or none — we'll recommend talent."],
  ["We check availability", "Our casting team contacts models privately, confirms consent and negotiates."],
  ["Accept a quotation", "Quotes appear in your account with line items. Accept or decline online."],
  ["Advance and contract", "We request the agreed advance, manage the contract and confirm the booking."],
  ["Shoot and settle", "We coordinate the shoot day and handle the balance and close-out."],
];
const MODEL = [
  ["Register for free", "Sign up with your email and mobile. Model registration is for adults (18+)."],
  ["Build your profile", "Add your cities, languages, categories, experience, private rate and follower count."],
  ["Add photos and an introduction", "Upload three or four photos. You can also add one optional intro video of up to 60 seconds."],
  ["Submit for review", "Our team checks your details and photos before your profile goes live."],
  ["Find gigs", "Review requirements and apply. Brands can see your application once your profile is live."],
  ["Get booked through us", "When a brand is interested, we contact you privately with the details and ask for your consent."],
];

export default function HowItWorks() {
  return (
    <div className="mx-auto max-w-[1240px] px-5 pt-12">
      <h1 className="max-w-3xl text-[42px] sm:text-[56px]">A managed agency, not an open marketplace</h1>
      <p className="mt-5 max-w-2xl text-[17px] text-muted">Brands never contact models directly. Every enquiry, negotiation, payment and contract is handled by our team, which keeps models safe and bookings reliable.</p>
      <div className="mt-14 grid gap-12 lg:grid-cols-2">
        {[["For brands", BRAND, "/register/brand", "Create a brand account"], ["For models", MODEL, "/register/model", "Register as a model"]].map(([title, steps, href, cta]) => (
          <section key={title as string}>
            <h2 className="text-[30px]">{title as string}</h2>
            <ol className="mt-6 divide-y divide-line border-y border-line">
              {(steps as string[][]).map(([t, d], i) => (
                <li key={t} className="grid grid-cols-[40px_1fr] gap-3 py-4">
                  <span className="font-display text-[22px] font-bold text-studio">{i + 1}</span>
                  <div><p className="font-semibold">{t}</p><p className="text-[15px] text-muted">{d}</p></div>
                </li>
              ))}
            </ol>
            <Link href={href as string} className="mt-6 inline-flex h-11 items-center rounded-full bg-ink px-6 text-sm font-semibold text-white">{cta as string}</Link>
          </section>
        ))}
      </div>
    </div>
  );
}
