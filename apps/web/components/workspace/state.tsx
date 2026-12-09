"use client";
import { QueryClient,QueryClientProvider,useQuery } from "@tanstack/react-query";
import { createContext,useContext,useState,useSyncExternalStore,type ReactNode } from "react";
import Link from "next/link";
import { Skeleton } from "@/components/ui/skeleton";
import { APIError,api } from "@/lib/api";

const Account=createContext("");
export function WorkspaceProviders({account,children}:{account:string;children:ReactNode}){
  const [client]=useState(()=>new QueryClient({defaultOptions:{queries:{staleTime:30000,retry:(count,error)=>!(error instanceof APIError&&error.status<500)&&count<1}}}));
  return <Account.Provider value={account}><QueryClientProvider client={client}>{children}</QueryClientProvider></Account.Provider>;
}
export const useAccount=()=>useContext(Account);
export function useAPI<T>(path:string,enabled=true){
  const account=useAccount();
  return useQuery({queryKey:[account,path],queryFn:({signal})=>api<T>(path,{signal}),enabled});
}
export function State({query,children}:{query:{isPending:boolean;error:unknown;refetch:()=>unknown};children:ReactNode}){
  if(query.isPending)return <div className="skeleton-stack" role="status" aria-label="Loading"><Skeleton/><Skeleton/><Skeleton/></div>;
  if(query.error)return <Failure error={query.error} retry={query.refetch}/>;
  return children;
}
export function Failure({error,retry}:{error:unknown;retry?:()=>unknown}) {
  const unauth=error instanceof APIError&&error.status===401;
  return <div className="notice" role="alert"><strong>{unauth?"Session expired":"Could not load this information"}</strong><p>{error instanceof Error?error.message:"Try again in a moment."}</p>
    {unauth?<Link href="/login" className="text-link">Sign in again</Link>:retry&&<button type="button" className="button secondary" onClick={()=>retry()}>Try again</button>}</div>;
}
export function Empty({title,body,href,label}:{title:string;body:string;href?:string;label?:string}){
  return <div className="notice"><h3>{title}</h3><p>{body}</p>{href&&<Link href={href} className="text-link">{label??"Continue"}</Link>}</div>;
}
const storageEvent="nextmove-device-storage";
function subscribe(fn:()=>void){window.addEventListener(storageEvent,fn);window.addEventListener("storage",fn);return()=>{window.removeEventListener(storageEvent,fn);window.removeEventListener("storage",fn);};}
export function useDevice<T>(namespace:string, fallback:T) {
  const account=useAccount();
  const key=`nextmove.${account}.${namespace}`;
  const raw=useSyncExternalStore(subscribe,()=>{try{return localStorage.getItem(key);}catch{return null;}},()=>null);
  let value=fallback;
  if(raw)try{value=JSON.parse(raw) as T;}catch{}
  function save(next:T){try{localStorage.setItem(key,JSON.stringify(next));window.dispatchEvent(new Event(storageEvent));}catch{}}
  return [value,save] as const;
}
