import { NextResponse } from "next/server";
import { apiOrigin, cookieOptions, sameOrigin, session, sessionName } from "@/lib/session";
import { supported } from "@/lib/api-routes";

export const runtime="nodejs";
const bodyLimit=8*1024*1024+65536;
function failure(status:number,message:string){return NextResponse.json({error:{message}},{status});}
async function proxy(request:Request,context:{params:Promise<{path:string[]}>}) {
  const path=(await context.params).path.join("/");
  if(!supported(request.method,path))return failure(404,"This request is unavailable.");
  if(request.method!=="GET"&&!sameOrigin(request))return failure(403,"Request origin could not be verified.");
  const active=await session();
  if(!active)return failure(401,"Sign in to continue.");
  const headers=new Headers({Authorization:`Bearer ${active.token}`});
  for(const key of ["Content-Type","Last-Event-ID"]) {
    const value=request.headers.get(key);if(value)headers.set(key,value);
  }
  try{
    let body:Uint8Array<ArrayBuffer>|undefined;
    if(request.body&&request.method!=="GET"){
      const chunks:Uint8Array[]=[];let total=0;
      const reader=request.body.getReader();
      while(true){
        const {done,value}=await reader.read();
        if(done)break;
        total+=value.byteLength;
        if(total>bodyLimit){await reader.cancel();return failure(413,"Upload an original PDF of 8 MiB or less.");}
        chunks.push(value);
      }
      body=new Uint8Array(total);let offset=0;
      for(const chunk of chunks){body.set(chunk,offset);offset+=chunk.length;}
    }
    const streaming=path.endsWith("/events");
    const signal=AbortSignal.any([request.signal,AbortSignal.timeout(streaming?45000:25000)]);
    const url=`${apiOrigin()}/v1/${path}${new URL(request.url).search}`;
    const upstream=await fetch(url,{method:request.method,headers,body,signal,cache:"no-store",redirect:"error"});
    const outgoing=new Headers({"Cache-Control":"no-store"});
    for(const key of ["Content-Type","Content-Disposition","Last-Event-ID","X-Request-ID","Retry-After"]) {
      const value=upstream.headers.get(key);if(value)outgoing.set(key,value);
    }
    if(streaming)outgoing.set("X-Accel-Buffering","no");
    const response=new NextResponse(upstream.body,{status:upstream.status,headers:outgoing});
    if(upstream.status===401||(path==="account/deletion"&&upstream.status===204))
      response.cookies.set(sessionName,"",{...cookieOptions(request),maxAge:0});
    return response;
  } catch{return failure(503,"The career service is temporarily unavailable.");}
}
export {proxy as GET,proxy as POST,proxy as PATCH,proxy as PUT,proxy as DELETE};
