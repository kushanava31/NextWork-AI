import type { MetadataRoute } from "next";
export default function sitemap():MetadataRoute.Sitemap {
  const origin = process.env.NEXTMOVE_SITE_URL;
  if(!origin)return [];
  return ["/","/features","/how-it-works","/opportunities","/for-students","/pricing","/about","/contact","/help","/changelog","/privacy","/terms"].map(path=>({url:new URL(path,origin).href}));
}
