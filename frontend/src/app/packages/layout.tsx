import RoleGate from "@/components/RoleGate";

export const metadata = { title: 'Portfolio shoot packages', robots: { index: false } };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <RoleGate role="model">{children}</RoleGate>;
}
