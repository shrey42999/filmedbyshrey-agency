import Portfolio from "@/components/Portfolio";

export const metadata = { title: "Portfolio editor", robots: { index: false, follow: false } };

export default function Editor() {
  return <Portfolio editing />;
}
