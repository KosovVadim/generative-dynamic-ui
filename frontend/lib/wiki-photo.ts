// Only public article names go to Wikipedia. The browser caches the result.
export async function wikiPhoto(asset: string, signal: AbortSignal): Promise<string | undefined> {
  const [type, latitude, longitude, title] = asset.split("|");
  if (type !== "wiki" || !title || title.length > 160 || /[:/#?]/.test(title)) return;
  const page = encodeURIComponent(title.replaceAll(" ", "_"));
  const response = await fetch("https://en.wikipedia.org/api/rest_v1/page/summary/" + page, {
    signal, referrerPolicy: "no-referrer", credentials: "omit", redirect: "error",
  });
  if (!response.ok) return;
  const data = await response.json();
  if (data.type !== "standard" || !data.coordinates || !data.thumbnail?.source) return;
  const { lat, lon } = data.coordinates;
  const distance = Math.hypot(lat - Number(latitude), (lon - Number(longitude)) * Math.cos(lat * Math.PI / 180));
  if (!(distance < 0.45)) return;
  const url = new URL(data.thumbnail.source);
  if (!["thumb.wikimedia.org", "upload.wikimedia.org"].includes(url.host) ||
      url.protocol !== "https:" || !/\.(jpe?g|webp)$/i.test(url.pathname) ||
      /(?:logo|flag_of|locator|coat_of_arms)/i.test(url.pathname)) return;
  return url.href;
}
