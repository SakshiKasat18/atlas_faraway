import type { Metadata } from "next";
import { Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  variable: "--font-jakarta",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Atlas Assurance | Infrastructure Governance",
  description: "From what was promised to what was observed, assessed and decided.",
  keywords: ["infrastructure assurance", "governance", "DPR analysis", "satellite monitoring", "procurement intelligence"],
  openGraph: {
    title: "ATLAS ASSURANCE",
    description: "Autonomous Assurance for Physical Infrastructure. Atlas detects. Atlas explains. Humans decide. Procurement learns.",
    type: "website",
  },
  twitter: {
    card: "summary",
    title: "ATLAS ASSURANCE",
    description: "Autonomous Assurance for Physical Infrastructure.",
  },
};


export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${jakarta.variable} h-full antialiased`}>
      <body className="min-h-full font-sans bg-background text-foreground">{children}</body>
    </html>
  );
}
