import type { Metadata } from "next";
import { Atkinson_Hyperlegible_Next, Newsreader } from "next/font/google";
import "./globals.css";

const atkinson = Atkinson_Hyperlegible_Next({ subsets: ["latin"], variable: "--font-atkinson" });
const newsreader = Newsreader({ subsets: ["latin"], variable: "--font-newsreader", weight: ["500", "600"] });

export const metadata: Metadata = {
  title: { default: "MedGuardian AI", template: "%s · MedGuardian AI" },
  description: "Patient-conditioned drug–drug interaction risk.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${atkinson.variable} ${newsreader.variable}`}>
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
