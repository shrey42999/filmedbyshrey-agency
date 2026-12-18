import RoleGate from "@/components/RoleGate";

export const metadata = { robots: { index: false } };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <RoleGate role="client">{children}</RoleGate>;
}
