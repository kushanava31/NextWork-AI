"use client";
import Link from "next/link";
import { usePathname,useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import { Dialog } from "radix-ui";
import { ArrowUpRight,Bell,Bookmark,BriefcaseBusiness,ChartNoAxesColumn,ChevronRight,Compass,FileText,GraduationCap,LayoutDashboard,Menu,PanelLeftClose,PanelLeftOpen,Search,Settings,Target,Terminal,Unplug,UserRound,X } from "lucide-react";
import { useEffect,useState,type ReactNode } from "react";
import { Brand } from "@/components/public-shell";
import { ThemeButton } from "@/components/theme";
import { type Page,type Schema } from "@/lib/api";
import { useAPI,useDevice } from "./state";

import { useBetaView } from "./beta-events";

const items=[
  ["Overview",[["Dashboard","dashboard",LayoutDashboard],["Assistant","agent",Terminal]]],
  ["Opportunities",[["Discover","discover",Compass],["Saved","saved",Bookmark],["Applications","applications",BriefcaseBusiness]]],
  ["Career",[["Career profile","career/profile",UserRound],["Skills","career/skills",Target],["Projects","career/projects",FileText],["Résumés","resumes",FileText],["Calendar","calendar",BriefcaseBusiness],["Skill gaps","career/skill-gaps",ChartNoAxesColumn],["Market intelligence","career/market-intelligence",ChartNoAxesColumn],["Learning","learning",GraduationCap],["Interviews","interviews",BriefcaseBusiness]]],
  ["Workspace",[["Notifications","notifications",Bell],["Integrations","integrations",Unplug],["Settings","settings/account",Settings]]],
] as const;

export function WorkspaceShell({children}:{children:ReactNode}){
  const pathname=usePathname();
  const router=useRouter();
  const [collapsed,setCollapsed]=useDevice("sidebar",false);
  const [drawer,setDrawer]=useState(false);
  const [palette,setPalette]=useState(false);
  const [search,setSearch]=useState("");
  const [debounced,setDebounced]=useState("");
  const identity=useAPI<Schema<"Identity">>("auth/me");
  const profile=useAPI<Schema<"ProfileView">>("profile");
  const results=useAPI<Page<Schema<"OpportunitySummary">>>(`opportunities?limit=5&q=${encodeURIComponent(debounced)}`,palette&&debounced.trim().length>=2);
  useEffect(()=>{const timer=setTimeout(()=>setDebounced(search.trim()),250);return()=>clearTimeout(timer);},[search]);
  useEffect(()=>{
    const handler=(event:KeyboardEvent)=>{
      if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==="k"){event.preventDefault();setPalette(v=>!v);}
      if(event.key==="Escape")setDrawer(false);
    };
    window.addEventListener("keydown",handler);return()=>window.removeEventListener("keydown",handler);
  },[]);
  useBetaView("return_visit");
  const operations=[
    ...(identity.data?.source_operator?[["Source administration","source-admin",Settings] as const]:[]),
    ...(identity.data?.beta_operator?[["Beta operations","beta-admin",Settings] as const]:[]),
  ];
  const navigation=operations.length?[...items,["Operations",operations] as const]:items;
  const active=navigation.flatMap(([,group])=>[...group]).find(([,href])=>pathname===`/app/${href}`||pathname.startsWith(`/app/${href}/`));
  function go(href:string){setPalette(false);setSearch("");router.push(href);}
  return <div className={`workspace-shell ${collapsed?"is-collapsed":""}`}>
    <aside className={`workspace-rail ${drawer?"is-open":""}`}>
      <div className="rail-brand"><Brand/><button className="icon-button desktop-collapse" onClick={()=>setCollapsed(!collapsed)} aria-label={collapsed?"Expand sidebar":"Collapse sidebar"}>{collapsed?<PanelLeftOpen size={18}/>:<PanelLeftClose size={18}/>}</button><button className="icon-button mobile-close" onClick={()=>setDrawer(false)} aria-label="Close workspace navigation"><X size={19}/></button></div>
      <nav aria-label="Workspace navigation">{navigation.map(([title,group])=><div className="rail-group" key={title}><h2>{title}</h2>{group.map(([label,href,Icon])=><Link aria-current={active?.[1]===href?"page":undefined} href={`/app/${href}`} key={href} title={label} onClick={()=>setDrawer(false)}><Icon size={16}/><span>{label}</span></Link>)}</div>)}</nav>
      <Link className="workspace-user" href="/app/settings/account" onClick={()=>setDrawer(false)}><span className="avatar"><UserRound size={15}/></span><span>{profile.data?.information.name||"My workspace"}</span></Link>
    </aside>
    {drawer&&<button className="drawer-veil" aria-label="Close workspace navigation" onClick={()=>setDrawer(false)}/>}
    <section className="workspace-body">
      <header className="workspace-header"><button className="icon-button workspace-menu" onClick={()=>setDrawer(!drawer)} aria-expanded={drawer} aria-label="Open workspace navigation"><Menu size={20}/></button><div className="breadcrumb"><Link href="/app/dashboard">Workspace</Link><ChevronRight size={14}/><span>{active?.[0]??"Settings"}</span></div>
      <div className="workspace-actions"><Dialog.Root open={palette} onOpenChange={(opened)=>{setPalette(opened);if(!opened)setSearch("");}}><Dialog.Trigger asChild><button className="palette-trigger"><Search size={16}/><span>Search workspace</span><kbd>⌘ K</kbd></button></Dialog.Trigger>
      <Dialog.Portal><Dialog.Overlay className="dialog-overlay"/><Dialog.Content className="command-dialog"><Dialog.Title className="sr-only">Search workspace</Dialog.Title><Dialog.Description className="sr-only">Find opportunities or jump to a workspace page.</Dialog.Description>
        <Command label="Workspace commands" shouldFilter={false}><div className="command-input"><Search size={17}/><Command.Input value={search} onValueChange={setSearch} placeholder="Search opportunities or pages…"/><Dialog.Close className="icon-button" aria-label="Close search"><X size={16}/></Dialog.Close></div><Command.List className="command-list">
          {palette&&debounced.length>=2&&<Command.Group heading="Opportunities">{results.isFetching&&<p className="command-hint" role="status">Searching…</p>}{results.error&&<p className="command-hint" role="alert">Search is temporarily unavailable.</p>}{results.data?.items.map(row=><Command.Item key={row.id} onSelect={()=>go(`/app/discover/${row.id}`)}><Compass size={15}/>{row.title}<small>{row.company}</small></Command.Item>)}<Command.Item onSelect={()=>go(`/app/discover?q=${encodeURIComponent(search)}`)}><Search size={15}/> Open full search</Command.Item></Command.Group>}
          <Command.Group heading="Go to">{navigation.flatMap(([,group])=>[...group]).filter(([label])=>label.toLowerCase().includes(search.toLowerCase())).map(([label,href,Icon])=><Command.Item key={href} onSelect={()=>go(`/app/${href}`)}><Icon size={15}/>{label}</Command.Item>)}</Command.Group>
        </Command.List></Command>
      </Dialog.Content></Dialog.Portal></Dialog.Root>
      <Link href="/app/notifications" aria-label="Notifications" className="icon-button"><Bell size={18}/></Link><ThemeButton/></div></header>
      <main className="workspace-content" id="main-content">{children}</main>
    </section>
  </div>;
}

export function Logout() {
  const cache=useQueryClient();
  const router=useRouter();
  const [pending,setPending]=useState(false);
  const [message,setMessage]=useState("");
  return <><button className="button secondary" disabled={pending} onClick={async()=>{
    setPending(true);setMessage("");
    try{
      const response=await fetch("/api/session",{method:"DELETE"});
      if(!response.ok)throw new Error();
      const {revoked}=await response.json();
      cache.clear();
      router.replace(revoked?"/login":"/login?revocation=unconfirmed");router.refresh();
    }catch{setMessage("Sign-out could not be confirmed. Try again.");setPending(false);}
  }}>{pending?"Signing out…":"Sign out"}<ArrowUpRight size={14}/></button>{message&&<p role="alert" className="error-text">{message}</p>}</>;
}

export function PageHeading({title,description,action}:{title:string;description?:string;action?:ReactNode}){
  return <div className="page-heading"><div><h1>{title}</h1>{description&&<p>{description}</p>}</div>{action}</div>;
}
