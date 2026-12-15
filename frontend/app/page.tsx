import Workspace from "./workspace";

export default async function Page({ searchParams }: {
  searchParams: Promise<{ demo?: string }>;
}) {
  const { demo } = await searchParams;
  return <>
    <meta name="forma-maps-key" content={process.env.YANDEX_MAPS_JS_KEY?.trim() ?? ""} />
    <Workspace demo={demo === "1"} />
  </>;
}
