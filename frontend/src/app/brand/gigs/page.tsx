import GigBoard from "@/components/GigBoard";

export const metadata = { title: "My gigs" };

export default async function Page({ searchParams }: { searchParams: Promise<{ new?: string }> }) {
  return <GigBoard brand create={(await searchParams).new === "1"} />;
}
