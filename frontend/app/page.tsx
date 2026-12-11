import Workspace from "./workspace";

export default async function Page({ searchParams }: {
  searchParams: Promise<{ demo?: string }>;
}) {
  const { demo } = await searchParams;
  return <Workspace demo={demo === "1"} />;
}
