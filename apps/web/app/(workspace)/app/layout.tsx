import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { session } from "@/lib/session";
import { WorkspaceProviders } from "@/components/workspace/state";
import { WorkspaceShell } from "@/components/workspace/shell";
export const metadata:Metadata={title:{template:"%s · Workspace | NextWork AI",default:"Workspace"},robots:{index:false,follow:false}};
export default async function Layout({children}:{children:React.ReactNode}){
  const active=await session();
  if(!active)redirect("/login");
  return <WorkspaceProviders key={active.userId} account={active.userId}><WorkspaceShell>{children}</WorkspaceShell></WorkspaceProviders>;
}
