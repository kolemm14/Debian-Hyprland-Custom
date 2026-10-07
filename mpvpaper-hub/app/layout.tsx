import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MPVpaper Hub · Fonds animés pour Linux",
  description: "Découvre des fonds d’écran issus de plusieurs sources, conserve leurs crédits et retrouve tes favoris avec les notes communes MPVpaper.",
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="fr" className="dark">
      <body className="antialiased">{children}</body>
    </html>
  );
}
