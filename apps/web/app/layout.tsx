import type { Metadata } from "next";
import { themeBootstrap } from "@/components/theme-script";
import "./globals.css";

const origin = process.env.NEXTMOVE_SITE_URL;
export const metadata:Metadata = {
  title: { default: "NextWork AI — Your next role, in focus", template:"%s · NextWork AI" },
  description: "Discover early-career opportunities in India, understand your fit, and track your next move.",
  ...(origin ? {metadataBase: new URL(origin)} : {}),
};
export default function RootLayout({children}:{children:React.ReactNode}) {
  return <html lang="en-IN" suppressHydrationWarning><head><script dangerouslySetInnerHTML={{__html:themeBootstrap}} /></head><body>
    <a href="#main-content" className="skip-link">Skip to content</a>{children}
  </body></html>;
}
