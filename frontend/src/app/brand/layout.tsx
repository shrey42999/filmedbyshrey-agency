import PortalNav from "@/components/PortalNav";
import RoleGate from "@/components/RoleGate";

const ITEMS = [
  { href: "/brand/gigs", label: "My gigs" },
  { href: "/brand/enquiries", label: "My enquiries" },
  { href: "/brand/enquiry/new", label: "New enquiry" },
  { href: "/brand/shortlist", label: "Shortlist" },
  { href: "/talent", label: "Find models" },
  { href: "/brand/company", label: "Company profile" },
  { href: "/brand/settings", label: "Account settings" },
];

export const metadata = { robots: { index: false } };

export default function BrandLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-[1240px] px-5 pt-8 lg:grid lg:grid-cols-[220px_1fr] lg:gap-10">
      <RoleGate role="client">
      <PortalNav items={ITEMS} />
      <div className="min-w-0">{children}</div>
      </RoleGate>
    </div>
  );
}
