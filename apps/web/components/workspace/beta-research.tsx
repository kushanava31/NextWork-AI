"use client";

import { useMutation } from "@tanstack/react-query";
import { useRef } from "react";
import { api, date, json, words } from "@/lib/api";
import { PageHeading } from "./shell";
import { Failure, State, useAPI } from "./state";
import { useBetaEvent } from "./beta-events";

const categories = ["bug", "feature", "recommendation", "extraction", "opportunity_data", "suspicious_listing", "security_privacy", "general"];
type Analytics = {enabled:boolean; participant:boolean};
type Invite = {id:string; cohort:string; status:string; expires_at:string};
type Report = {id:string; category:string; severity:string; comment?:string; diagnostic_id?:string; satisfaction?:number; received_at:string};
type Counts = Record<string, number>;
type Metrics = {
  cohorts: Record<string, Counts>; registered:number; opted_in:number; weekly_active:number; returning:number;
  participants_by_event:Counts; reports_by_category:Counts; judgments:Record<string,unknown>;
  time_to_first_relevant:{participants:number; median_seconds:number|null};
  feedback:{feedback_responses:number; feedback:Record<string,{responses:number;mean?:number;counts?:Counts}>; workflow_status:Counts};
  agent:{runs:number; completed:number; input_tokens:number; output_tokens:number; provider_cost_usd:number|null};
  source_coverage: Record<string,unknown>; database_health:string; enrollment_open:boolean; launch_gate:string;
};

export function AnalyticsChoice(){
  const consent=useAPI<Analytics>("beta/analytics");
  const save=useMutation({mutationFn:(enabled:boolean)=>api("beta/analytics",json("PUT",{enabled})),onSuccess:()=>consent.refetch()});
  return <section className="workspace-panel stack-section"><h2>Optional beta analytics</h2>
    <p>Share feature activity with NextWork to help evaluate the beta. Events contain an account reference, a timestamp and an action name. You can turn this off and erase past events here.</p>
    <State query={consent}>{consent.data?.participant?<label className="check-label">
      <input type="checkbox" checked={consent.data.enabled} disabled={save.isPending} onChange={event=>save.mutate(event.currentTarget.checked)}/> Share activity for beta research
    </label>:<p>Activity collection is off for this account.</p>}</State>
    {save.error&&<Failure error={save.error}/>}
  </section>;
}

export function ReportIssue(){
  const form=useRef<HTMLFormElement>(null);
  const record=useBetaEvent();
  const save=useMutation({mutationFn:(data:FormData)=>api<{id:string}>("beta/reports",json("POST",{
    category:data.get("category"),comment:data.get("comment"),
    diagnostic_id:data.get("diagnostic_id")||null,
    satisfaction:data.get("satisfaction")?Number(data.get("satisfaction")):null,
  })),onSuccess:()=>{form.current?.reset();record("feedback_submitted");}});
  return <section className="workspace-panel stack-section"><h2>Report a problem or suggest a change</h2>
    <p>The beta team reads submitted reports. Share only the details needed to investigate, and add a diagnostic ID if one was displayed.</p>
    <form ref={form} className="form-grid" onSubmit={event=>{event.preventDefault();save.mutate(new FormData(event.currentTarget));}}>
      <label className="field">Category<select name="category">{categories.map(item=><option key={item} value={item}>{words(item)}</option>)}</select></label>
      <label className="field">Details (optional)<textarea name="comment" maxLength={800} placeholder="Describe what you expected and what happened. Leave out personal or confidential information."/></label>
      <label className="field">Diagnostic ID (optional)<input name="diagnostic_id" autoComplete="off" maxLength={36}/></label>
      <label className="field">Satisfaction (optional)<select name="satisfaction"><option value="">Skip</option>{[1,2,3,4,5].map(n=><option key={n}>{n}</option>)}</select></label>
      <div><button className="button primary" disabled={save.isPending}>Submit report</button></div>
    </form>
    {save.error&&<Failure error={save.error}/>}
    {save.isSuccess&&<p role="status">Report received. Reference {save.data.id}.</p>}
  </section>;
}

const questionLabels={
  relevant:"Relevant to your search?",academic_eligibility:"Academically eligible?",location_fit:"Location a fit?",
  role_fit:"Role a fit?",skills_fit:"Skills a fit?",would_apply:"Would you apply?",seen_before:"Seen this listing before?",
};

export function OpportunityJudgment({id}:{id:string}){
  const save=useMutation({mutationFn:(data:FormData)=>api(`beta/judgments/${id}`,json("PUT",Object.fromEntries(
    Array.from(data).filter(([,v])=>v!=="").map(([key,value])=>[key,key==="reason"?value:value==="yes"])
  )))});
  return <details className="workspace-panel stack-section"><summary>Rate this opportunity for the beta</summary>
    <p>Choose the questions you want to answer. A new response replaces your previous one for this listing.</p>
    <form className="form-grid" onSubmit={event=>{event.preventDefault();save.mutate(new FormData(event.currentTarget));}}>
      {Object.entries(questionLabels).map(([key,label])=><label className="field" key={key}>{label}
        <select name={key}><option value="">Skip / unsure</option><option value="yes">Yes</option><option value="no">No</option></select>
      </label>)}
      <label className="field">Why it missed the mark<select name="reason"><option value="">Skip</option>{["eligibility","location","role","skills","stale","already_seen","other"].map(reason=><option key={reason} value={reason}>{words(reason)}</option>)}</select></label>
      <div><button className="button primary" disabled={save.isPending}>Save opportunity rating</button></div>
    </form>
    {save.error&&<Failure error={save.error}/>}
    {save.isSuccess&&<p role="status">Rating saved.</p>}
  </details>;
}

export function BetaAdmin(){
  const metrics=useAPI<Metrics>("beta/admin/metrics");
  const allowed=metrics.isSuccess;
  const invites=useAPI<Invite[]>("beta/admin/invites",allowed);
  const reports=useAPI<Report[]>("beta/admin/reports",allowed);
  const form=useRef<HTMLFormElement>(null);
  const add=useMutation({mutationFn:(data:FormData)=>api<Invite>("beta/admin/invites",json("POST",{
    email:data.get("email"),cohort:data.get("cohort"),days:Number(data.get("days")),adult_confirmed:data.has("adult_confirmed"),
  })),onSuccess:()=>{form.current?.reset();void invites.refetch();void metrics.refetch();}});
  const expire=useMutation({mutationFn:(id:string)=>api(`beta/admin/invites/${id}`,{method:"DELETE"}),onSuccess:()=>{void invites.refetch();void metrics.refetch();}});
  const value=metrics.data;
  return <><PageHeading title="Beta operations" description="Cohort progress, field reports and the gates for opening enrollment."/>
    <State query={metrics}>{value&&<>
      <section className="workspace-panel"><h2>Release status</h2><p>Launch decision: <strong>{words(value.launch_gate)}</strong>. Enrollment is {value.enrollment_open?"open":"paused"}. Database is {value.database_health}.</p>
        <p>{value.registered} registered · {value.opted_in} opted in to activity measurement · {value.weekly_active} active in 7 days · {value.returning} returned on a later day.</p>
        <p>Onboarding completed: {value.participants_by_event.onboarding_completed??0} observed out of {value.opted_in} opted in. {value.participants_by_event.profile_ready??0} saved a target role.</p>
        <p>Time to first relevant rating: {value.time_to_first_relevant.participants} participants. {value.time_to_first_relevant.median_seconds==null?"Median displayed with at least five participants.":`Median ${Math.round(value.time_to_first_relevant.median_seconds/60)} minutes.`}</p>
      </section>
      <section className="workspace-panel stack-section"><h2>Cohorts and invitations</h2>
        {Object.entries(value.cohorts).map(([cohort,counts])=><p key={cohort}><strong>{cohort}</strong> · {counts.invited??0} invited · {counts.registered??0} registered · {counts.expired??0} expired</p>)}
        <form ref={form} className="form-grid" onSubmit={event=>{event.preventDefault();add.mutate(new FormData(event.currentTarget));}}>
          <label className="field">Participant email<input name="email" type="email" required maxLength={254} autoComplete="off"/></label>
          <label className="field">Cohort slug<input name="cohort" required pattern="[a-z][a-z0-9\-]{0,31}" maxLength={32} placeholder="pilot-1"/></label>
          <label className="field">Days until expiry<input name="days" type="number" defaultValue="7" min="1" max="14" required/></label>
          <label className="check-label"><input name="adult_confirmed" type="checkbox" required/> Adult eligibility confirmed</label>
          <div><button className="button primary" disabled={!value.enrollment_open||add.isPending}>Create invitation</button></div>
        </form>
        {add.isSuccess&&<p role="status">Invitation recorded. Send approved instructions through your enrollment process.</p>}
        {(add.error||expire.error)&&<Failure error={add.error??expire.error}/>}
        <State query={invites}>{invites.data?.map(entry=><div className="record-row" key={entry.id}><span><strong>{entry.cohort} · {words(entry.status)}</strong><small>{entry.id} · expires {date(entry.expires_at)}</small></span>{entry.status==="invited"&&<button className="button secondary" disabled={expire.isPending} onClick={()=>expire.mutate(entry.id)}>Expire invite</button>}</div>)}</State>
      </section>
      <section className="workspace-panel stack-section"><h2>Research and reliability</h2>
        <p>{value.feedback.feedback_responses} experience surveys · {String(value.judgments.responses??0)} opportunity ratings · {value.agent.completed} completed of {value.agent.runs} agent runs.</p>
        <p>Provider token usage: {value.agent.input_tokens} input and {value.agent.output_tokens} output. {value.agent.provider_cost_usd==null?"Provider billing is unavailable in this view.":`Reported cost: $${value.agent.provider_cost_usd}.`}</p>
        {[["Feature usage",value.participants_by_event],["Opportunity ratings",value.judgments],["Survey measures",value.feedback.feedback],["Source coverage",value.source_coverage],["Workflow health",value.feedback.workflow_status]].map(([label,entries])=><details key={String(label)}><summary>{String(label)}</summary><dl>{Object.entries(entries).filter(([,item])=>!Array.isArray(item)).map(([key,item])=><div className="record-row" key={key}><dt>{words(key)}</dt><dd>{item==null?"Unavailable":typeof item==="object"?Object.entries(item).map(([field,count])=>`${words(field)} ${typeof count==="object"?JSON.stringify(count):count}`).join(" · "):String(item)}</dd></div>)}</dl></details>)}
      </section>
      <section className="workspace-panel stack-section"><h2>Reported issues</h2><p>{value.reports_by_category.security_privacy??0} security or privacy reports in the last 90 days.</p>
        <State query={reports}>{reports.data?.length?reports.data.map(item=><details key={item.id} className="evidence-finding"><summary>{words(item.category)} · {words(item.severity)} · {date(item.received_at)}</summary>{item.comment&&<p className="preline">{item.comment}</p>}<p>Report {item.id}{item.diagnostic_id?` · diagnostic ${item.diagnostic_id}`:""}{item.satisfaction?` · satisfaction ${item.satisfaction}/5`:""}</p></details>):<p>No reports available.</p>}</State>
      </section>
    </>}</State></>;
}
