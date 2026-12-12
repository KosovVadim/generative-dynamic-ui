import type { Metadata } from "next";
import "./globals.css";
import "./composition.css";

export const metadata: Metadata = {
  title: "Generative Dynamic UI",
  icons: { icon: "/icons/tools.svg" },
  description: "Интерактивные рабочие пространства",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ru"><body>{children}</body></html>;
}
