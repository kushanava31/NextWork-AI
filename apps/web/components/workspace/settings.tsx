"use client";
import { AccountData, BetaFeedback } from "./beta-controls";

import Link from "next/link";
import { useMutation,useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight } from "lucide-react";
import { date,api,json,type Page,type Schema,words } from "@/lib/api";
import { Logout,PageHeading } from "./shell";
import { PreferencesForm } from "./forms";
import { Empty,Failure,State,useAPI,useDevice } from "./state";
import { ThemeButton } from "@/components/theme";
import { useState } from "react";

export function Integrations({embedded=false}:{embedded?:boolean}){
  const cache=useQueryClient();
  const integration=useAPI<Schema<"IntegrationsView">>("integrations");
  const [confirm,setConfirm]=useState<"gmail"|"calendar"|null>(null);
  const settings=integration.data;
  const toggle=useMutation({mutationFn:({key,enabled}:{key:string;enabled:boolean})=>api(`integrations/workflows/${key}`,json("PUT",{enabled})),onSuccess:()=>cache.invalidateQueries()});
  const revoke=useMutation({mutationFn:(provider:string)=>api<Schema<"Revocation">>(`integrations/${provider}`,{method:"DELETE"}),onSuccess:()=>{setConfirm(null);cache.invalidateQueries();}});
  return <>{!embedded&&<PageHeading title="Integrations" description="Check provider grants, revoke access and choose background workflows."/>}<State query={integration}><div className="workspace-grid">
    <section className="workspace-panel"><h2>Connected accounts</h2>{(["gmail","calendar"] as const).map(key=>{
      const connection=settings?.connections.find(item=>item.integration===key);
      return <div key={key} className="evidence-finding"><div className="view-bar"><strong>{key==="gmail"?"Gmail":"Google Calendar"}</strong><span className="tag">{words(connection?.status??"Not connected")}</span></div>
      <p>{key==="gmail"?"Career signals from an authorised mailbox label.":"Private reminders in an app-created calendar."}</p>
      {connection?.status==="active"?confirm===key?<div className="button-row"><button className="button danger" disabled={revoke.isPending} onClick={()=>revoke.mutate(key)}>Confirm revoke</button><button className="button secondary" onClick={()=>setConfirm(null)}>Cancel</button></div>:<button className="button secondary" onClick={()=>setConfirm(key)}>Revoke {key==="gmail"?"Gmail":"Calendar"}</button>:<p className="inset-note">Initial consent is completed through the operator CLI.</p>}</div>;
    })}<div className="evidence-finding"><h3>GitHub</h3><p>Authorised GitHub projects are imported through the operator CLI and appear under Career projects.</p></div>
      {revoke.error&&<Failure error={revoke.error}/>}
      {revoke.isSuccess&&<p role="status">{revoke.data.provider_revocation_confirmed?"Access revoked.":"Local access revoked. Verify the provider grant in your Google account."}</p>}
    </section>
    <section className="workspace-panel"><h2>Background workflows</h2>{(["gmail","calendar","recommendations","reminders","briefing"] as const).map(key=><label className="record-row" key={key}><span><strong>{words(key)}</strong><small>{settings?.enabled.includes(key)?"Enabled":"Off"}</small></span><input type="checkbox" aria-label={`Enable ${key} workflow`} checked={settings?.enabled.includes(key)??false} disabled={toggle.isPending} onChange={e=>toggle.mutate({key,enabled:e.target.checked})}/></label>)}{toggle.error&&<Failure error={toggle.error}/>}</section>
  </div></State></>;
}

export function Notifications({interviews=false}:{interviews?:boolean}){
  const [offset,setOffset]=useState(0);
  const notices=useAPI<Page<Schema<"NotificationView">>>(`notifications?limit=20&offset=${offset}`);
  const rows=(notices.data?.items??[]).filter(n=>!interviews||n.kind.toLowerCase().includes("interview"));
  return <><PageHeading title={interviews?"Interviews":"Notifications"} description={interviews?"Recruitment signals are possible invitations. Confirm dates and details with the employer.":"Daily briefings, reminders and recruiter signals from enabled workflows."}/>
    <State query={notices}>{rows.length?<section className="workspace-panel">{rows.map((row,i)=>{
      const applicationId=typeof row.data.application_id==="string"?row.data.application_id:null;
      return <article className="evidence-finding" key={i}><span className="tag">{interviews?"Possible interview signal":words(row.kind)}</span><p>{date(row.created_at)}</p>{typeof row.data.summary==="string"&&<p>{row.data.summary}</p>}{applicationId&&<Link className="text-link" href={`/app/applications/${applicationId}`}>Open related application <ArrowUpRight size={14}/></Link>}</article>;
    })}</section>:<Empty title={interviews?"No interview signals on this page":"No notifications yet"} body="Enable the relevant workflows to receive updates when evidence is available." href="/app/integrations" label="View integrations"/>}
    {(offset>0||notices.data?.next_offset!=null)&&<div className="pagination"><button className="button secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-20))}>Previous</button><button className="button secondary" disabled={notices.data?.next_offset==null} onClick={()=>setOffset(notices.data?.next_offset??0)}>Next</button></div>}</State></>;
}
export function Settings({section}:{section:string}){
  const profile=useAPI<Schema<"ProfileView">>("profile",section==="account"||section==="preferences");
  const me=useAPI<Schema<"Identity">>("auth/me",section==="account");
  const [ignored,setSaved]=useDevice<string[]>("saved",[]);
  const [,setSearches]=useDevice<string[]>("searches",[]);
  const [,setMilestones]=useDevice<string[]>("milestones",[]);
  const [,setOnboarding]=useDevice<string>("onboarding","profile");
  const [cleared,setCleared]=useState(false);
  function clearDevice(){setSaved([]);setSearches([]);setMilestones([]);setOnboarding("profile");setCleared(true);}
  const title=section==="preferences"?"Preferences":section==="privacy"?"Privacy":section==="permissions"?"Permissions":"Account";
  return <><PageHeading title={title} description="Manage how your NextWork workspace uses and displays your information."/><nav aria-label="Settings sections" className="subnav">{["account","preferences","privacy","permissions"].map(key=><Link key={key} href={`/app/settings/${key}`} aria-current={section===key?"page":undefined}>{words(key)}</Link>)}</nav>
  <section className="workspace-panel stack-section">
    {section==="account"&&<><h2>Current session</h2><State query={me}><p>{profile.data?.information.name??"Personal workspace"} · expires {date(me.data?.expires_at)}</p></State><div className="button-row stack-section"><Logout/></div></>}
    {section==="preferences"&&<><h2>Display</h2><ThemeButton/><hr/><h2>Career preferences</h2><State query={profile}>{profile.data&&<PreferencesForm preferences={profile.data.preferences}/>}</State></>}
    {section==="privacy"&&<><h2>Device storage</h2><p>{ignored.length} saved opportunities on this device. Your account documents and application records live in the backend.</p><div className="button-row stack-section"><button className="button secondary" onClick={clearDevice}>Clear device saves and progress</button><Link className="text-link" href="/privacy">Read privacy information</Link></div>{cleared&&<p role="status">Device saves and milestone progress cleared.</p>}</>}
    {section==="permissions"&&<><h2>Authorised capabilities</h2><p>Agent requests require consent. The workspace has no automatic recruiter messages or employer submission. Gmail and Calendar grants can be revoked in Integrations.</p><Link className="text-link" href="/app/integrations">Manage integrations <ArrowUpRight size={15}/></Link></>}
  </section>{section==="privacy"&&<><AccountData clearDevice={clearDevice}/><BetaFeedback/></>}</>;
}
