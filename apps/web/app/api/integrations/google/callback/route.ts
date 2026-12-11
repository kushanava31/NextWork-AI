import { NextResponse } from "next/server";
import { apiOrigin,session } from "@/lib/session";

export async function GET(request:Request){
  const url=new URL(request.url);
  const destination=new URL("/app/integrations",process.env.NEXTMOVE_SITE_URL||url.origin);
  const code=url.searchParams.get("code"),state=url.searchParams.get("state");
  const account=await session();
  let connected=false;
  if(account&&code&&state&&code.length<=3000&&/^[a-zA-Z0-9_-]{43}$/.test(state)){
    try{
      const reply=await fetch(`${apiOrigin()}/v1/integrations/google/complete`,{
        method:"POST",headers:{Authorization:`Bearer ${account.token}`,"Content-Type":"application/json"},
        body:JSON.stringify({code,state}),cache:"no-store",signal:AbortSignal.timeout(16000),
      });
      connected=reply.ok;
    }catch{}
  }
  destination.searchParams.set("google",connected?"connected":"incomplete");
  const response=NextResponse.redirect(destination,303);
  response.headers.set("Referrer-Policy","no-referrer");
  response.headers.set("Cache-Control","no-store");
  return response;
}
