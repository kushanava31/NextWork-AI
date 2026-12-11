import { NextResponse } from "next/server";
import { apiOrigin, cookieOptions, sameOrigin, seal, session, sessionName } from "@/lib/session";

function failure(status:number,message:string) {return NextResponse.json({error:{message}},{status});}
export async function POST(request:Request) {
  if(!sameOrigin(request))return failure(403,"Request origin could not be verified.");
  let token:unknown;
  let input:Record<string,unknown>;
  try {
    const body=await request.text();
    if(body.length>1200)return failure(422,"Enter valid sign-in information.");
    input=JSON.parse(body);
    if(!input||typeof input!=="object"||Array.isArray(input))return failure(422,"Enter valid sign-in information.");
    token=input.token;
  } catch {return failure(422,"Enter valid sign-in information.");}
  if("email" in input||"code" in input){
    try{
      const verification="code" in input;
      const response=await fetch(`${apiOrigin()}/v1/auth/email/${verification?"verify":"request"}`,{
        method:"POST",headers:{"Content-Type":"application/json"},cache:"no-store",
        body:JSON.stringify(input),signal:AbortSignal.timeout(8000),
      });
      if(!response.ok){
        const body=await response.json().catch(()=>null);
        return failure(response.status,body?.error?.message??"Check your sign-in information or try again later.");
      }
      if(!verification)return new NextResponse(null,{status:204,headers:{"Cache-Control":"no-store"}});
      const result=await response.json();
      const authenticated=NextResponse.json({newAccount:result.new_account},{headers:{"Cache-Control":"no-store"}});
      authenticated.cookies.set(sessionName,seal({token:result.token,userId:result.user_id,expiresAt:result.expires_at}),{
        ...cookieOptions(request),expires:new Date(result.expires_at),
      });
      return authenticated;
    }catch{return failure(503,"Email sign-in is currently unavailable.");}
  }
  if(typeof token!=="string"||!/^nm_[A-Za-z0-9_-]{43}$/.test(token))return failure(422,"Enter an issued access token.");
  try {
    const upstream=await fetch(`${apiOrigin()}/v1/auth/me`,{headers:{Authorization:`Bearer ${token}`},cache:"no-store",signal:AbortSignal.timeout(8000)});
    if(!upstream.ok)return failure(upstream.status===401?401:upstream.status===429?429:503,upstream.status===401?"This token is invalid, expired or revoked.":upstream.status===429?"Too many requests. Try again in a minute.":"The sign-in service is unavailable.");
    const {user_id,expires_at}=await upstream.json();
    const response=NextResponse.json({userId:user_id},{headers:{"Cache-Control":"no-store"}});
    response.cookies.set(sessionName,seal({token,userId:user_id,expiresAt:expires_at}),{...cookieOptions(request),expires:new Date(expires_at)});
    return response;
  } catch { return failure(503,"The sign-in service is unavailable."); }
}
export async function DELETE(request:Request) {
  if(!sameOrigin(request))return failure(403,"Request origin could not be verified.");
  const active=await session();
  let revoked=true;
  if(active) {
    try {
      const result=await fetch(`${apiOrigin()}/v1/auth/session`,{method:"DELETE",headers:{Authorization:`Bearer ${active.token}`},signal:AbortSignal.timeout(5000)});
      revoked=result.ok||result.status===401;
    } catch { revoked=false; }
  }
  const response=NextResponse.json({revoked});
  response.cookies.set(sessionName,"",{...cookieOptions(request),maxAge:0});
  return response;
}
