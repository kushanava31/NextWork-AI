"use client";
import { AnalyticsChoice, ReportIssue } from "./beta-research";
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
import { WorkspacePreferences } from "./persistent";

export function Integrations({embedded=false}:{embedded?:boolean}){
  const cache=useQueryClient();
  const integration=useAPI<Schema<"IntegrationsView">>("integrations");
  const [confirm,setConfirm]=useState<"gmail"|"calendar"|null>(null);
  const settings=integration.data;
  const mailErase=useMutation({mutationFn:()=>api("integrations/mail/data",{method:"DELETE"}),onSuccess:()=>cache.invalidateQueries()});
  const google=useMutation({mutationFn:({key,label}:{key:string;label:string|null})=>api<{url:string}>(`integrations/google/${key}/start`,json("POST",{label})),onSuccess:data=>{const external=new URL(data.url);if(external.origin==="https://accounts.google.com")window.location.assign(external.href);}});
  const github=useMutation({mutationFn:(data:FormData)=>api("workspace/github/import",json("POST",{owner:data.get("owner"),repository:data.get("repository"),token:data.get("token")})),onSuccess:()=>cache.invalidateQueries()});

  const toggle=useMutation({mutationFn:({key,enabled}:{key:string;enabled:boolean})=>api(`integrations/workflows/${key}`,json("PUT",{enabled})),onSuccess:()=>cache.invalidateQueries()});
  const revoke=useMutation({mutationFn:(provider:string)=>api<Schema<"Revocation">>(`integrations/${provider}`,{method:"DELETE"}),onSuccess:()=>{setConfirm(null);cache.invalidateQueries();}});
  return <>{!embedded&&<PageHeading title="Integrations" description="Check provider grants, revoke access and choose background workflows."/>}<State query={integration}><div className="workspace-grid">
    <section className="workspace-panel"><h2>Connected accounts</h2>{(["gmail","calendar"] as const).map(key=>{
      const connection=settings?.connections.find(item=>item.integration===key);
      return <div key={key} className="evidence-finding"><div className="view-bar"><strong>{key==="gmail"?"Gmail":"Google Calendar"}</strong><span className="tag">{words(connection?.status??"Not connected")}</span></div>
      <p>{key==="gmail"?"Career signals from an authorised mailbox label.":"Private reminders in an app-created calendar."}</p>
      {connection?.status==="active"?confirm===key?<div className="button-row"><button className="button danger" disabled={revoke.isPending} onClick={()=>revoke.mutate(key)}>Confirm revoke</button><button className="button secondary" onClick={()=>setConfirm(null)}>Cancel</button></div>:<button className="button secondary" onClick={()=>setConfirm(key)}>Revoke {key==="gmail"?"Gmail":"Calendar"}</button>:settings?.google_web_available?<form className="form-grid" onSubmit={event=>{event.preventDefault();const form=new FormData(event.currentTarget);google.mutate({key,label:key==="gmail"?String(form.get("label")):null});}}>{key==="gmail"&&<><label className="field">Dedicated Gmail label<input name="label" required maxLength={100}/></label><p>Gmail authorizes read access to the mailbox. NextWork processes only labelled recruitment metadata.</p></>}<button className="button secondary" disabled={google.isPending}>Connect {key==="gmail"?"Gmail":"Calendar"}</button></form>:<p className="inset-note">Browser connection is awaiting provider and operator approval.</p>}</div>;
    })}{google.error&&<Failure error={google.error}/>}<div className="evidence-finding"><h3>GitHub</h3><p>Authorize only the repository you want inspected. Use a fine-grained, expiring read token and revoke it from GitHub after use.</p>{settings?.github_import_available?<form className="form-grid" onSubmit={event=>{event.preventDefault();const form=event.currentTarget;github.mutate(new FormData(form),{onSettled:()=>form.reset()});}}><label className="field">Repository owner<input name="owner" required maxLength={100}/></label><label className="field">Repository name<input name="repository" required maxLength={100}/></label><label className="field">Read token<input name="token" type="password" required autoComplete="off" maxLength={300}/></label><button className="button secondary" disabled={github.isPending}>Import or refresh selected repository</button></form>:<p className="inset-note">Browser imports are awaiting operator approval.</p>}{github.isSuccess&&<p role="status">Import complete. Review evidence in Projects.</p>}{github.error&&<Failure error={github.error}/>}</div>
      <button className="button secondary" disabled={mailErase.isPending||settings?.connections.some(record=>record.integration==="gmail"&&record.status==="active")} onClick={()=>{if(window.confirm("Remove all retained Gmail signals from your account?"))mailErase.mutate();}}>Remove retained Gmail signals</button>{mailErase.isSuccess&&<p role="status">Retained Gmail signals removed.</p>}{mailErase.error&&<Failure error={mailErase.error}/>}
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
      return <article className="evidence-finding" key={i}><span className="tag">{interviews?"Possible interview signal":words(row.kind)}</span><p>{date(row.created_at)}</p>{typeof row.data.signal_id==="string"&&row.data.review_required===true&&row.kind!=="job_alert"&&<SignalReview id={row.data.signal_id} suggested={typeof row.data.suggested_application_id==="string"?row.data.suggested_application_id:""}/>}{typeof row.data.summary==="string"&&<p>{row.data.summary}</p>}{applicationId&&<Link className="text-link" href={`/app/applications/${applicationId}`}>Open related application <ArrowUpRight size={14}/></Link>}</article>;
    })}</section>:<Empty title={interviews?"No interview signals on this page":"No notifications yet"} body="Enable the relevant workflows to receive updates when evidence is available." href="/app/integrations" label="View integrations"/>}
    {(offset>0||notices.data?.next_offset!=null)&&<div className="pagination"><button className="button secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-20))}>Previous</button><button className="button secondary" disabled={notices.data?.next_offset==null} onClick={()=>setOffset(notices.data?.next_offset??0)}>Next</button></div>}</State></>;
}
export function Settings({section}:{section:string}){
  const profile=useAPI<Schema<"ProfileView">>("profile",section==="account"||section==="preferences");
  const me=useAPI<Schema<"Identity">>("auth/me",section==="account");
  const [ignored,setSaved]=useDevice<string[]>("saved",[]);
  const [searches,setSearches]=useDevice<string[]>("searches",[]);
  const [milestones,setMilestones]=useDevice<string[]>("milestones",[]);
  const [onboarding,setOnboarding]=useDevice<string>("onboarding","profile");
  const [cleared,setCleared]=useState(false);
  const agreement=useAPI<{version:string|null;recorded_at:string|null}>("auth/consent",section==="account");
  const imported=useMutation({mutationFn:()=>api("workspace/import",json("POST",{saved:ignored.slice(0,50),preferences:{saved_searches:searches.slice(0,50),milestones:milestones.slice(0,200),onboarding}}))});
  const revokeAll=useMutation({mutationFn:()=>api("auth/sessions",{method:"DELETE"}),onSuccess:async()=>{await fetch("/api/session",{method:"DELETE"});window.location.assign("/login");}});

  function clearDevice(){setSaved([]);setSearches([]);setMilestones([]);setOnboarding("profile");setCleared(true);}
  const title=section==="preferences"?"Preferences":section==="privacy"?"Privacy":section==="permissions"?"Permissions":"Account";
  return <><PageHeading title={title} description="Manage how your NextWork workspace uses and displays your information."/><nav aria-label="Settings sections" className="subnav">{["account","preferences","privacy","permissions"].map(key=><Link key={key} href={`/app/settings/${key}`} aria-current={section===key?"page":undefined}>{words(key)}</Link>)}</nav>
  <section className="workspace-panel stack-section">
    {section==="account"&&<><h2>Current session</h2><State query={me}><p>{profile.data?.information.name??"Personal workspace"} · expires {date(me.data?.expires_at)}</p></State><div className="button-row stack-section"><Logout/><button className="button secondary" onClick={()=>revokeAll.mutate()} disabled={revokeAll.isPending}>Sign out all devices</button></div>{revokeAll.error&&<Failure error={revokeAll.error}/>}<p>{agreement.data?.version?`Beta consent ${agreement.data.version} · ${date(agreement.data.recorded_at)}`:"This is an operator-created workspace."}</p></>}
    {section==="preferences"&&<><h2>Display</h2><ThemeButton/><hr/><h2>Career preferences</h2><State query={profile}>{profile.data&&<PreferencesForm preferences={profile.data.preferences}/>}</State></>}
    {section==="privacy"&&<><h2>Device storage</h2><p>{ignored.length} saved opportunities on this device. Your account documents and application records live in the backend.</p><div className="button-row stack-section"><button className="button secondary" onClick={()=>imported.mutate()} disabled={imported.isPending}>Import device saves into this account</button><button className="button secondary" onClick={clearDevice}>Clear device saves and progress</button><Link className="text-link" href="/privacy">Read privacy information</Link></div>{imported.isSuccess&&<p role="status">Device saves imported.</p>}{imported.error&&<Failure error={imported.error}/>}
    {cleared&&<p role="status">Device saves and milestone progress cleared.</p>}</>}
    {section==="permissions"&&<><h2>Authorised capabilities</h2><p>Agent requests require consent. The workspace has no automatic recruiter messages or employer submission. Gmail and Calendar grants can be revoked in Integrations.</p><Link className="text-link" href="/app/integrations">Manage integrations <ArrowUpRight size={15}/></Link></>}
  </section>{section==="preferences"&&<WorkspacePreferences/>}{section==="privacy"&&<><AccountData clearDevice={clearDevice}/><AnalyticsChoice/><BetaFeedback/><ReportIssue/></>}</>;
}

function SignalReview({id,suggested}:{id:string;suggested:string}){
  const apps=useAPI<Page<Schema<"HistoryEntry">>>("applications?limit=50");
  const cache=useQueryClient();
  const save=useMutation({mutationFn:(application_id:string|null)=>api(`integrations/mail/${id}`,json("PUT",{application_id})),onSuccess:()=>cache.invalidateQueries({predicate:q=>String(q.queryKey[1]).startsWith("notifications")})});
  return <form className="form-grid" onSubmit={event=>{event.preventDefault();const selection=String(new FormData(event.currentTarget).get("application")??"");save.mutate(selection||null);}}>
    <label className="field">Review possible application link<select name="application" defaultValue={suggested}><option value="">Leave unlinked</option>{apps.data?.items.filter(row=>row.state==="reported").map(row=><option key={row.id} value={row.id}>{row.job_title} · {row.employer}</option>)}</select></label>
    <button className="button secondary" disabled={save.isPending}>Save review</button>{save.error&&<Failure error={save.error}/>}
  </form>;
}
