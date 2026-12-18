import PortalNav from "@/components/PortalNav";
import RoleGate from "@/components/RoleGate";

const ITEMS = [
  { href: "/model/gigs", label: "Find gigs" },
  { href: "/model/dashboard", label: "Dashboard" },
  { href: "/model/profile", label: "Profile details" },
  { href: "/model/photos", label: "Photos & video" },
  { href: "/model/preview", label: "Preview" },
  { href: "/model/requests", label: "Portfolio shoots" },
  { href: "/model/bookings", label: "Bookings" },
  { href: "/model/settings", label: "Account settings" },
];

export const metadata = { robots: { index: false } };

export default function ModelLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-[1240px] px-5 pt-8 lg:grid lg:grid-cols-[220px_1fr] lg:gap-10">
      <RoleGate role="model">
      <PortalNav items={ITEMS} />
      <div className="min-w-0">{children}</div>
      </RoleGate>
    </div>
  );
}
