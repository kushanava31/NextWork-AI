"use client";

import Link from "next/link";
import { ArrowRight, Bell, Compass, FileText, Target } from "lucide-react";
import { date, externalUrl, type Page, type Schema, words } from "@/lib/api";
import { PageHeading } from "./shell";
import { Empty, State, useAPI } from "./state";

export function Dashboard(){
  const profile=useAPI<Schema<"ProfileView">>("profile");
  const recommendations=useAPI<Schema<"Ranking">>("recommendations?limit=4");
  const applications=useAPI<Page<Schema<"HistoryEntry">>>("applications?limit=8");
  const notices=useAPI<Page<Schema<"NotificationView">>>("notifications?limit=8");
  const runs=useAPI<Page<Schema<"RunSummary">>>("agent/runs?limit=3");
  const name=profile.data?.information.name?.trim().split(/\s+/)[0];
  const briefing=notices.data?.items.find(n=>n.kind==="briefing");
  const role=profile.data?.preferences.target_roles?.[0];
  return <>
    <PageHeading title={name?`Welcome, ${name}`:"Your career dashboard"} description="See your next useful action, recent matches and application updates." action={<Link href="/app/discover" className="button primary">Explore opportunities <ArrowRight size={16}/></Link>}/>
    <State query={profile}><section className="next-action"><span className="panel-icon"><Target size={21}/></span><div><h2>{role?`Explore the market for ${role}`:"Choose a role to work towards"}</h2><p>{role?"Review opportunity evidence and choose a skill or project to work on next.":"Add your interests and experience so your recommendations have useful context."}</p></div><Link className="button secondary" href={role?`/app/career/skill-gaps?role=${encodeURIComponent(role)}`:"/onboarding"}>{role?"Review skill gaps":"Set up profile"}<ArrowRight size={15}/></Link></section></State>
    <div className="workspace-grid">
      <section className="workspace-panel"><h2><Compass size={18}/> {role?"Recommended opportunities":"Opportunities to explore"}</h2><State query={recommendations}>
        {recommendations.data?.results.length ? recommendations.data.results.map(row=><Link className="record-row" href={`/app/discover/${row.opportunity_id}`} key={row.opportunity_id}><span><strong>{row.title}</strong><small>{row.company} · {words(row.eligibility)}</small></span>{role&&<span className="tag">{Math.round(row.relevance_score)} fit</span>}</Link>):<Empty title="No ranked opportunities" body="Explore available roles or review your profile preferences." href="/app/discover" label="Open discovery"/>}
      </State></section>
      <section className="workspace-panel"><h2><Bell size={18}/> Briefing and signals</h2><State query={notices}>{briefing?<><p className="inset-note">Daily briefing · {date(briefing.created_at)}</p>{Array.isArray(briefing.data.recommendations)&&briefing.data.recommendations.map((item,index)=>{
          if(!item||typeof item.title!=="string")return null;
          const url=externalUrl(typeof item.source_url==="string"?item.source_url:null);
          return <div className="record-row" key={index}><span><strong>{item.title}</strong>{typeof item.company==="string"&&<small>{item.company}</small>}</span>{url&&<a href={url} rel="noreferrer" target="_blank" className="text-link">Source <ArrowRight size={15}/></a>}</div>;
        })}</>:<p className="inset-note">No daily briefing yet. You can enable briefings in Integrations.</p>}
        {notices.data?.items.filter(n=>n.kind!=="briefing").slice(0,4).map((item,i)=><Link key={i} className="record-row" href="/app/notifications"><span><strong>{words(item.kind)}</strong><small>{date(item.created_at)}</small></span><ArrowRight size={16}/></Link>)}
        <Link className="text-link" href="/app/notifications">View notifications</Link></State>
      </section>
      <section className="workspace-panel"><h2><FileText size={18}/> Recent applications</h2><State query={applications}>{applications.data?.items.length?applications.data.items.slice(0,4).map(item=><Link className="record-row" key={item.id} href={`/app/applications/${item.id}`}><span><strong>{item.job_title}</strong><small>{item.employer} · {date(item.updated_at)}</small></span><span className="tag">{item.state==="reported"?"Applicant-reported":words(item.state)}</span></Link>):<Empty title="No applications yet" body="Prepare an application from any supported listing." href="/app/discover" label="Find a listing"/>}</State></section>
      <section className="workspace-panel"><h2>Recent assistant activity</h2><State query={runs}>{runs.data?.items.length?runs.data.items.map(item=><Link className="record-row" href={`/app/agent/${item.run_id}`} key={item.run_id}><span><strong>Research turn</strong><small>{date(item.started_at)}</small></span><span className="tag">{words(item.status)}</span></Link>):<Empty title="No research turns yet" body="Ask the assistant to find evidence in the catalogue." href="/app/agent" label="Open assistant"/>}</State>
      <p className="inset-note">Confirmed interviews and deadlines are not available as a schedule. Review individual listings and recruitment signals.</p></section>
    </div>
  </>;
}
