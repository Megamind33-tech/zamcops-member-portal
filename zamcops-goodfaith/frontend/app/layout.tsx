import type { Metadata, Viewport } from "next";
import { Fraunces, Inter } from "next/font/google";
import "./globals.css";

const display = Fraunces({ subsets: ["latin"], variable: "--font-display", display: "swap" });
const body = Inter({ subsets: ["latin"], variable: "--font-body", display: "swap" });

// Applies the saved theme before first paint so there is no flash. Dark unless the member chose light.
const THEME_SCRIPT = "try{var t=localStorage.getItem('zam-theme');document.documentElement.dataset.theme=t==='light'?'light':'dark'}catch(e){}";

export const metadata: Metadata = {
  title: "ZAMCOPS Membership & Repertoire Portal",
  description: "Register as a composer, author or music publisher, and register your musical works with ZAMCOPS.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0d1914" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="dark" suppressHydrationWarning className={`${display.variable} ${body.variable}`}>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body>{children}</body>
    </html>
  );
}
