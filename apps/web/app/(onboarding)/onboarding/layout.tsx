import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { session } from "@/lib/session";
import { PublicShell } from "@/components/public-shell";
import { WorkspaceProviders } from "@/components/workspace/state";
export const metadata:Metadata={title:"Onboarding",robots:{index:false,follow:false}};
export default async function Layout({children}:{children:React.ReactNode}){
  const account=await session();
  if(!account)redirect("/login");
  return <WorkspaceProviders key={account.userId} account={account.userId}><PublicShell>{children}</PublicShell></WorkspaceProviders>;
}
