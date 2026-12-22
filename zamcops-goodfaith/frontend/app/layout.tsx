import type { Metadata, Viewport } from "next";
import { Archivo } from "next/font/google";
import "./globals.css";

// One family. The width axis gives headings the broad, heavy cut of the ZAMCOPS wordmark.
const body = Archivo({ subsets: ["latin"], variable: "--font-body", display: "swap", axes: ["wdth"] });

// Applies the saved theme before first paint so there is no flash. Light unless the member chose dark.
const THEME_SCRIPT = "try{var t=localStorage.getItem('zam-theme');document.documentElement.dataset.theme=t==='dark'?'dark':'light'}catch(e){}";

export const metadata: Metadata = {
  title: "ZAMCOPS Membership & Repertoire Portal",
  description: "Register as a composer, author or music publisher, and register your musical works with ZAMCOPS.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover", themeColor: "#ffffff" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning className={body.variable}>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body>{children}</body>
    </html>
  );
}
