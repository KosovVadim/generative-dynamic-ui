import type { Metadata, Viewport } from "next";
import "./globals.css";
import "./composition.css";

export const metadata: Metadata = {
  title: "Forma",
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, title: "Forma", statusBarStyle: "black-translucent" },
  icons: { icon: "/icons/forma-app.svg", apple: "/icons/forma-192.png?v=2" },
  description: "Интерактивные рабочие пространства",
};

export const viewport: Viewport = {
  themeColor: "#f9f9f9",
  viewportFit: "cover",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ru"><body>{children}</body></html>;
}
