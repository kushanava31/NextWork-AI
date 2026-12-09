import type { MetadataRoute } from "next";
export default function robots():MetadataRoute.Robots {
  return {rules:{userAgent:"*",allow:"/",disallow:["/app","/onboarding","/api","/login","/signup"]},sitemap:process.env.NEXTMOVE_SITE_URL?new URL("/sitemap.xml",process.env.NEXTMOVE_SITE_URL).href:undefined};
}
