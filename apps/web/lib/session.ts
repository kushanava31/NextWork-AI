import "server-only";
import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { cookies } from "next/headers";

export const sessionName = "nextmove_session";
type Session = { token:string; userId:string; expiresAt:string };
const aad = Buffer.from("nextmove-web/session/v1");
function key() {
  const value = Buffer.from(process.env.NEXTMOVE_WEB_SESSION_KEY ?? "", "base64");
  if(value.length !== 32) throw new Error("NEXTMOVE_WEB_SESSION_KEY must be a base64-encoded 32-byte key.");
  return value;
}
export function seal(value:Session) {
  const iv=randomBytes(12);
  const cipher=createCipheriv("aes-256-gcm",key(),iv);
  cipher.setAAD(aad);
  const data=Buffer.concat([cipher.update(JSON.stringify(value),"utf8"),cipher.final()]);
  return Buffer.concat([iv,cipher.getAuthTag(),data]).toString("base64url");
}
export async function session():Promise<Session|null> {
  const value=(await cookies()).get(sessionName)?.value;
  if(!value || value.length>1500)return null;
  try {
    const bytes=Buffer.from(value,"base64url");
    const cipher=createDecipheriv("aes-256-gcm",key(),bytes.subarray(0,12));
    cipher.setAAD(aad);cipher.setAuthTag(bytes.subarray(12,28));
    const info=JSON.parse(Buffer.concat([cipher.update(bytes.subarray(28)),cipher.final()]).toString("utf8")) as Session;
    return Date.parse(info.expiresAt)>Date.now()?info:null;
  } catch {return null;}
}
export function apiOrigin() {
  return (process.env.NEXTMOVE_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/,"");
}
export function cookieOptions(request:Request) {
  const protocol = new URL(request.url).protocol;
  return {httpOnly:true,secure:protocol==="https:"||process.env.NEXTMOVE_WEB_ENFORCE_SECURE==="true",sameSite:"lax" as const,path:"/"};
}
export function sameOrigin(request:Request) {
  const origin=request.headers.get("origin");
  if (origin === null) return false;
  try {return new URL(origin).origin === new URL(process.env.NEXTMOVE_SITE_URL || request.url).origin;} catch{return false;}
}
