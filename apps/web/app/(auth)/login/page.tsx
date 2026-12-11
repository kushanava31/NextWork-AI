import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { session } from "@/lib/session";
import { EmailForm } from "./email-form";
import { LoginForm } from "./login-form";
export const metadata:Metadata={title:"Sign in",robots:{index:false,follow:false}};
export default async function Login({searchParams}:{searchParams:Promise<{revocation?:string}>}){
  if(await session())redirect("/app/dashboard");
  const {revocation}=await searchParams;
  return <div className="auth-page"><div className="auth-panel"><h1>Sign in</h1><p>Open your NextWork workspace.</p>{revocation==="unconfirmed"&&<p role="status">The browser session was cleared. Server token revocation could not be confirmed.</p>}<EmailForm/><details className="stack-section"><summary>Operator access token</summary><LoginForm/></details><Link href="/signup" className="text-link">How beta access works</Link></div></div>;
}
