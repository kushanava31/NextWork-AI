import type { components } from "@/lib/api.generated";
export type Schema<K extends keyof components["schemas"]> = components["schemas"][K];
export type Page<T>={items:T[];next_offset:number|null};
export class APIError extends Error {
  constructor(public status:number,message:string,public requestId?:string){super(message);}
}
export async function api<T>(path:string, options:RequestInit={}):Promise<T> {
  const response=await fetch(`/api/backend/${path}`,{cache:"no-store",...options});
  if(!response.ok){
    const body=await response.json().catch(()=>null);
    throw new APIError(response.status,body?.error?.message??"This request could not be completed.",response.headers.get("X-Request-ID")??undefined);
  }
  if(response.status===204)return undefined as T;
  return response.json() as Promise<T>;
}
export function json(method:string,value:unknown):RequestInit {
  return {method,headers:{"Content-Type":"application/json"},body:JSON.stringify(value)};
}
export function words(value:string){return value.replaceAll("-"," ").replaceAll("_"," ");}
export function date(value?:string|null){return value?new Intl.DateTimeFormat("en-IN",{dateStyle:"medium",timeZone:"Asia/Kolkata"}).format(new Date(value)):"Not provided";}
export function externalUrl(value?:string|null) {
  try {const url=new URL(value??"");return url.protocol==="https:"&&!url.username&&!url.password?url.href:null;}catch{return null;}
}
export function postingHost(value?: string | null) {
  const url = externalUrl(value);
  return url ? new URL(url).hostname : "";
}
