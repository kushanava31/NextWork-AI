"use client";

import Link from "next/link";
import { useState,type FormEvent } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation,useQueryClient } from "@tanstack/react-query";
import { api,externalUrl,json,type Page,type Schema } from "@/lib/api";
import { Documents } from "./forms";
import { PageHeading } from "./shell";
import { Empty,Failure,State,useAPI } from "./state";
import type { Item } from "./persistent";

function useItems<T>(kind:string){
  const path=`workspace/items/${kind}`;
  const query=useAPI<Item<T>[]>(path);
  const cache=useQueryClient();
  const save=useMutation({mutationFn:({key,data}:{key:string;data:T})=>api(`${path}/${key}`,json("PUT",data)),onSuccess:()=>cache.invalidateQueries({predicate:q=>q.queryKey[1]===path})});
  const remove=useMutation({mutationFn:(key:string)=>api(`${path}/${key}`,{method:"DELETE"}),onSuccess:()=>cache.invalidateQueries({predicate:q=>q.queryKey[1]===path})});
  return {query,save,remove};
}
const uid=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
type CalendarEvent={title:string;starts_at:string;category:string;confirmed:boolean;notes:string};
const ist=new Intl.DateTimeFormat("en-IN",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Kolkata"});

export function CareerCalendar(){
  const {query,save,remove}=useItems<CalendarEvent>("calendar");
  const deadlines=useAPI<Schema<"ProgrammeView">[]>("workspace/deadlines");
  function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();const form=event.currentTarget;const data=new FormData(form);
    const starts=new Date(String(data.get("when"))+"+05:30");
    if(!Number.isFinite(starts.valueOf()))return;
    save.mutate({key:crypto.randomUUID(),data:{title:String(data.get("title")),starts_at:starts.toISOString(),category:String(data.get("category")),confirmed:data.has("confirmed"),notes:String(data.get("notes"))}},{onSuccess:()=>form.reset()});
  }
  return <><PageHeading title="Career calendar" description="Track private deadlines, interviews and milestones in India time."/>
    <div className="detail-grid"><section className="workspace-panel"><h2>My calendar</h2><State query={query}>{query.data?.length?[...query.data].sort((a,b)=>a.data.starts_at.localeCompare(b.data.starts_at)).map(item=><article className="record-row" key={item.key}><span><strong>{item.data.title}</strong><small>{ist.format(new Date(item.data.starts_at))} IST · {item.data.confirmed?"Confirmed by you":"Tentative"} · {item.data.category}</small><span>{item.data.notes}</span></span><button className="button secondary" onClick={()=>remove.mutate(item.key)}>Remove</button></article>):<p>No personal events yet.</p>}</State>{remove.error&&<Failure error={remove.error}/>}</section>
    <section className="workspace-panel"><h2>Add private event</h2><form className="form-grid" onSubmit={submit}>
      <label className="field">Event title<input name="title" required maxLength={150}/></label><label className="field">Date and time in India<input type="datetime-local" required name="when"/></label>
      <label className="field">Event type<select name="category">{["deadline","assessment","interview","follow-up","learning"].map(value=><option key={value} value={value}>{value}</option>)}</select></label>
      <label className="check-label"><input name="confirmed" type="checkbox"/>I confirmed this date</label><label className="field">Notes<textarea name="notes" maxLength={1000}/></label><button className="button primary" disabled={save.isPending}>Add event</button>
    </form>{save.error&&<Failure error={save.error}/>}</section></div>
    <section className="workspace-panel stack-section"><h2>Published programme deadlines</h2><State query={deadlines}>{deadlines.data?.length?deadlines.data.map(row=><article className="record-row" key={row.source_key+row.external_id}><span>{row.title}<small>{row.deadline} · Published date, time unspecified</small></span>{externalUrl(row.source_url)&&<a className="text-link" href={row.source_url} target="_blank" rel="noreferrer">Original announcement</a>}</article>):<p>No current deadlines from approved sources.</p>}</State></section></>;
}

type Resume={title:string;body:string;original_id:string|null;opportunity_id:string|null};
export function ResumeWorkspace(){
  const docs=useAPI<Page<Schema<"DocumentSummary">>>("documents?limit=30");
  const {query,save,remove}=useItems<Resume>("resume");
  const [active,setActive]=useState<string|null>(null),[title,setTitle]=useState(""),[body,setBody]=useState(""),[original,setOriginal]=useState("");
  const params=useSearchParams();
  const opportunity=params.get("opportunity")??"";
  const draft=useAPI<Preparation>(`workspace/resume/${opportunity}`,uid.test(opportunity));
  const load=useMutation({mutationFn:(id:string)=>api<Schema<"DocumentView">>(`documents/${id}`),onSuccess:doc=>{setBody(doc.pages.join("\n\n"));setOriginal(doc.id);}});
  return <><PageHeading title="Résumés" description="Keep original uploads separate from editable role-specific versions."/>
    <div className="detail-grid"><section className="workspace-panel"><h2>Original uploads</h2><Documents/><State query={docs}>{docs.data?.items.filter(row=>row.kind==="resume").map(row=><div className="record-row" key={row.id}><strong>{row.filename}</strong><div className="button-row"><a className="text-link" href={`/api/backend/documents/${row.id}/original`} download>Download original</a><button className="button secondary" onClick={()=>load.mutate(row.id)}>Start from extracted text</button></div></div>)}</State>{load.error&&<Failure error={load.error}/>}<p className="inset-note">Originals uploaded before this feature may need to be uploaded again.</p></section>
    <section className="workspace-panel"><h2>{active?"Edit résumé version":"New résumé version"}</h2>
    {draft.data?.draft&&<div className="notice"><strong>Suggested phrasing from reviewed project evidence</strong><p>{draft.data.draft}</p><button type="button" className="button secondary" onClick={()=>setBody(previous=>[previous,draft.data?.draft].filter(Boolean).join("\n\n"))}>Add to edited text</button></div>}
    {draft.error&&<Failure error={draft.error}/>}
    <form className="form-grid" onSubmit={event=>{event.preventDefault();const key=active??crypto.randomUUID();save.mutate({key,data:{title,body,original_id:original||null,opportunity_id:uid.test(opportunity)?opportunity:null}},{onSuccess:()=>setActive(key)});}}>
       <label className="field">Version name<input required maxLength={150} value={title} onChange={event=>setTitle(event.target.value)}/></label>
       <label className="field">Résumé draft<textarea rows={14} required maxLength={20000} value={body} onChange={event=>setBody(event.target.value)}/></label>
       <div className="button-row"><button className="button primary" disabled={save.isPending}>Save version</button><button type="button" className="button secondary" onClick={()=>{setActive(null);setTitle("");setBody("");setOriginal("");}}>New version</button>{active&&<Link className="text-link" href={`/app/resumes/${active}`}>Print or save PDF</Link>}</div>
       {save.isSuccess&&<p role="status">Version saved.</p>}{save.error&&<Failure error={save.error}/>}
    </form><h3>Saved versions</h3><State query={query}>{query.data?.map(item=><div className="record-row" key={item.key}><button className="text-link" onClick={()=>{setActive(item.key);setTitle(item.data.title);setBody(item.data.body);setOriginal(item.data.original_id??"");}}>{item.data.title}</button><button className="button secondary" onClick={()=>remove.mutate(item.key)}>Remove</button></div>)}</State>{remove.error&&<Failure error={remove.error}/>}</section></div></>;
}
export function PrintResume({id}:{id:string}){
  const {query}=useItems<Resume>("resume");
  const saved=query.data?.find(item=>item.key===id);
  return <State query={query}>{saved?<section className="workspace-panel resume-print"><button className="button secondary no-print" onClick={()=>window.print()}>Print or save PDF</button><h1>{saved.data.title}</h1><p className="preline">{saved.data.body}</p></section>:<Empty title="Résumé unavailable" body="Choose a saved version in your account." href="/app/resumes"/>}</State>;
}

type Preparation={title:string;company:string;topics:string[];practice_questions:string[];source_url:string;draft:string|null;projects:{title:string;matching_skills:string[]}[]};
type Practice={opportunity_id:string;prompt:string;answer:string};
const behavioral=["Describe a time you revised an approach after a test failed. What did you measure?","Describe your individual contribution to a collaborative project and how you validated it."];
export function InterviewWorkspace(){
  const params=useSearchParams(),initial=params.get("opportunity")??"";
  const [input,setInput]=useState(initial),[opportunity,setOpportunity]=useState(initial),[prompt,setPrompt]=useState(""),[answer,setAnswer]=useState("");
  const practice=useAPI<Preparation>(`workspace/interview/${opportunity}`,uid.test(opportunity));
  const {query,save,remove}=useItems<Practice>("interview");
  const questions=practice.data?[...practice.data.practice_questions,...behavioral,"Sketch a solution and describe its complexity, inputs and edge cases."]:behavioral;
  return <><PageHeading title="Interview preparation" description="Use a listing and your project evidence to practise. Questions are practice prompts."/>
    <form className="filter-bar" onSubmit={event=>{event.preventDefault();setOpportunity(input);setPrompt("");}}><label className="field grow">Opportunity ID<input value={input} onChange={event=>setInput(event.target.value.trim())} required pattern={uid.source}/></label><button className="button primary">Load practice topics</button><Link className="text-link" href="/app/discover">Choose a listing</Link></form>
    <div className="detail-grid"><section className="workspace-panel"><h2>Practice questions</h2>{practice.error&&<Failure error={practice.error}/>}
      {practice.data&&<><p>{practice.data.title} · {practice.data.company}</p>{externalUrl(practice.data.source_url)&&<a className="text-link" href={practice.data.source_url} target="_blank" rel="noreferrer">Listing evidence</a>}{practice.data.projects.map(project=><p key={project.title}>{project.title} · {project.matching_skills.join(", ")}</p>)}</>}
      {questions.map(question=><div className="record-row" key={question}><button className="text-link" onClick={()=>setPrompt(question)}>{question}</button></div>)}
      <form className="form-grid" onSubmit={event=>{event.preventDefault();save.mutate({key:crypto.randomUUID(),data:{opportunity_id:opportunity,prompt,answer}},{onSuccess:()=>setAnswer("")});}}>
        <label className="field">Answer to {prompt||"a selected question"}<textarea value={answer} onChange={event=>setAnswer(event.target.value)} required maxLength={4000}/></label><button className="button primary" disabled={!practice.data||!prompt||save.isPending}>Save practice attempt</button>
      </form>{save.error&&<Failure error={save.error}/>}
    </section><section className="workspace-panel"><h2>Practice history</h2><State query={query}>{query.data?.length?query.data.map(item=><article className="evidence-finding" key={item.key}><h3>{item.data.prompt}</h3><p className="preline">{item.data.answer}</p><p>Review whether you gave a concrete example, described your own contribution and explained how you checked the result.</p><button className="button secondary" onClick={()=>remove.mutate(item.key)}>Remove attempt</button></article>):<p>No practice attempts saved.</p>}</State></section></div></>;
}

type Message={application_id:string;purpose:string;body:string};
export function MessageComposer({id}:{id:string}){
  const [purpose,setPurpose]=useState("follow-up"),[body,setBody]=useState("");
  const {query,save}=useItems<Message>("message");
  const build=useMutation({mutationFn:()=>api<{subject:string;body:string}>(`workspace/communication/${id}?purpose=${purpose}`),onSuccess:result=>setBody(result.body)});
  const saved=query.data?.find(row=>row.key===`${id}-${purpose}`);
  return <section className="workspace-panel stack-section"><h2>Recruiter message draft</h2><p>Review the text before sending it yourself.</p><label className="field">Message purpose<select value={purpose} onChange={event=>{setPurpose(event.target.value);setBody("");}}>{["follow-up","inquiry","referral","interview-confirmation","thank-you"].map(value=><option key={value} value={value}>{value}</option>)}</select></label>
    <div className="button-row"><button className="button secondary" onClick={()=>build.mutate()} disabled={build.isPending}>Prepare draft</button>{saved&&<button className="button secondary" onClick={()=>setBody(saved.data.body)}>Load saved draft</button>}</div>
    {build.data&&<p>{build.data.subject}</p>}
    <label className="field">Draft text<textarea maxLength={4000} rows={8} value={body} onChange={event=>setBody(event.target.value)}/></label>
    <button className="button secondary" disabled={!body.trim()||save.isPending} onClick={()=>save.mutate({key:`${id}-${purpose}`,data:{application_id:id,purpose,body}})}>Save message draft</button>
    {save.isSuccess&&<p role="status">Draft saved.</p>}{(build.error||save.error)&&<Failure error={build.error||save.error}/>}
  </section>;
}
