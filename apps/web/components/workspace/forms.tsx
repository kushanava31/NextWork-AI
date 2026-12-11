"use client";

import { useMutation,useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api,json,type Page,type Schema,words,date } from "@/lib/api";
import { Empty,Failure,State,useAPI } from "./state";

import { useBetaEvent } from "./beta-events";

export function ProfileForm({inform}:{inform:Schema<"ProfileInfo">}){
  const cache=useQueryClient();
  const [education,setEducation]=useState<Schema<"Education">[]>(inform.education);
  const mutation=useMutation({
    mutationFn:(value:Schema<"ProfileInfo">)=>api<void>("profile",json("PUT",value)),
    onSuccess:()=>cache.invalidateQueries(),
  });
  return <form className="form-grid" onSubmit={event=>{
    event.preventDefault();const data=new FormData(event.currentTarget);
    const v=(key:string)=>String(data.get(key)??"").trim();
    mutation.mutate({...inform,name:v("name")||null,email:v("email")||null,phone:v("phone")||null,location:v("location")||null,
      work_authorized_countries:v("countries")?v("countries").split(",").map(x=>x.trim().toUpperCase()).filter(Boolean):null,
      professional_experience_years:v("experience")?Number(v("experience")):null,education});
  }}>
    <label className="field">Name<input name="name" autoComplete="name" defaultValue={inform.name??""} maxLength={120}/></label>
    <label className="field">Email<input name="email" type="email" autoComplete="email" defaultValue={inform.email??""}/></label>
    <label className="field">Phone<input name="phone" type="tel" autoComplete="tel" defaultValue={inform.phone??""}/></label>
    <label className="field">Location<input name="location" defaultValue={inform.location??""}/></label>
    <label className="field">Work-authorised country codes<input name="countries" placeholder="IN" defaultValue={inform.work_authorized_countries?.join(", ")??""}/></label>
    <label className="field">Years of professional experience<input name="experience" type="number" min={0} max={80} step="0.5" defaultValue={inform.professional_experience_years??""}/></label>
    <div className="full-row"><h3>Education</h3>
      {education.map((entry,index)=><fieldset className="education-row form-grid" key={index}><legend>Education {index+1}</legend>
        <label className="field">Institution<input value={entry.institution} required onChange={e=>setEducation(education.map((item,i)=>i===index?{...item,institution:e.target.value}:item))}/></label>
        <label className="field">Degree<input value={entry.degree??""} onChange={e=>setEducation(education.map((item,i)=>i===index?{...item,degree:e.target.value||null}:item))}/></label>
        <label className="field">Discipline<input value={entry.discipline??""} onChange={e=>setEducation(education.map((item,i)=>i===index?{...item,discipline:e.target.value||null}:item))}/></label>
        <label className="field">Graduation year<input type="number" min={1990} max={2100} value={entry.graduation_year??""} onChange={e=>setEducation(education.map((item,i)=>i===index?{...item,graduation_year:e.target.value?Number(e.target.value):null}:item))}/></label>
        <button className="button secondary" type="button" onClick={()=>setEducation(education.filter((_,i)=>i!==index))}>Remove education {index+1}</button>
      </fieldset>)}
      <button className="button secondary" type="button" onClick={()=>setEducation([...education,{institution:""}])}>Add education</button>
    </div>
    <div className="full-row"><button className="button primary" disabled={mutation.isPending}>{mutation.isPending?"Saving…":"Save profile"}</button>
      {mutation.isSuccess&&<p role="status" className="saved-feedback">Profile saved.</p>}{mutation.error&&<Failure error={mutation.error}/>}</div>
  </form>;
}

function csv(value:FormDataEntryValue|null){return String(value??"").split(",").map(x=>x.trim()).filter(Boolean);}
export function PreferencesForm({preferences,goalsOnly=false}:{preferences:Schema<"CareerPreferences">;goalsOnly?:boolean}){
  const record=useBetaEvent();
  const cache=useQueryClient();
  const mutation=useMutation({
    mutationFn:(value:Schema<"CareerPreferences">)=>api<void>("profile/preferences",json("PUT",value)),
    onSuccess:(_result,value)=>{if(value.target_roles.length)record("profile_ready");void cache.invalidateQueries();},
  });
  return <form className="form-grid" onSubmit={event=>{event.preventDefault();const form=new FormData(event.currentTarget);
    const updated={...preferences,target_roles:csv(form.get("roles"))};
    if(!goalsOnly){
      updated.locations=csv(form.get("locations"));updated.work_modes=csv(form.get("modes"));updated.employment_types=csv(form.get("employment"));
      updated.minimum_monthly_stipend_inr=form.get("stipend")?Number(form.get("stipend")):null;updated.notes=String(form.get("notes")??"").trim()||null;
    }
    mutation.mutate(updated);
  }}>
    <label className="field full-row">Target roles <span className="muted">Separate roles with commas.</span><input name="roles" defaultValue={preferences.target_roles.join(", ")} placeholder="Backend engineer, Data analyst"/></label>
    {!goalsOnly&&<>
      <label className="field">Preferred locations<input name="locations" defaultValue={preferences.locations.join(", ")} placeholder="Bengaluru, Pune"/></label>
      <label className="field">Work modes<input name="modes" defaultValue={preferences.work_modes.join(", ")} placeholder="remote, hybrid"/></label>
      <label className="field">Employment types<input name="employment" defaultValue={preferences.employment_types.join(", ")} placeholder="internship, full-time"/></label>
      <label className="field">Minimum monthly stipend (INR)<input name="stipend" type="number" min={0} defaultValue={preferences.minimum_monthly_stipend_inr??""}/></label>
      <label className="field full-row">Notes<textarea name="notes" defaultValue={preferences.notes??""}/></label>
    </>}
    <div className="full-row"><button className="button primary" disabled={mutation.isPending}>{mutation.isPending?"Saving…":"Save preferences"}</button>
      {mutation.isSuccess&&<p role="status" className="saved-feedback">Preferences saved.</p>}{mutation.error&&<Failure error={mutation.error}/>}</div>
  </form>;
}
function FactRow({doc,fact}:{doc:string;fact:Schema<"Fact">}){
  const record=useBetaEvent();
  const cache=useQueryClient();
  const [corrected,setCorrected]=useState(fact.corrected_value??fact.original_value);
  const mutation=useMutation({mutationFn:(decision:"accepted"|"rejected")=>api<Schema<"Fact">>(`documents/${doc}/facts`,json("PATCH",{fact_id:fact.id,decision,corrected_value:decision==="accepted"?corrected:null})),onSuccess:()=>{record("profile_reviewed");void cache.invalidateQueries();}});
  return <div className="review-row"><label className="field">{words(fact.field)}<input value={corrected} onChange={e=>setCorrected(e.target.value)}/></label><span className="tag">{words(mutation.data?.state??fact.state)}</span><div className="button-row"><button type="button" className="button secondary" disabled={!corrected.trim()||mutation.isPending} onClick={()=>mutation.mutate("accepted")}>Accept</button><button type="button" className="button secondary" disabled={mutation.isPending} onClick={()=>mutation.mutate("rejected")}>Reject</button></div>{mutation.error&&<Failure error={mutation.error}/>}</div>;
}
export function Documents(){
  const record=useBetaEvent();
  const cache=useQueryClient();
  const [selected,setSelected]=useState("");
  const [offset,setOffset]=useState(0);
  const documents=useAPI<Page<Schema<"DocumentSummary">>>(`documents?limit=10&offset=${offset}`);
  const document=useAPI<Schema<"DocumentView">>(`documents/${selected}`,Boolean(selected));
  const upload=useMutation({mutationFn:(body:FormData)=>{
    const file=body.get("file");
    if(!(file instanceof File)||!file.size||!file.name.toLowerCase().endsWith(".pdf")||file.size>8*1024*1024)throw new Error("Choose a PDF up to 8 MiB.");
    return api<Schema<"DocumentView">>("documents",{method:"POST",body});
  },onSuccess:result=>{record("resume_uploaded");setSelected(result.id);setOffset(0);cache.invalidateQueries();}});
  return <><form className="form-grid" onSubmit={e=>{e.preventDefault();upload.mutate(new FormData(e.currentTarget));}}>
    <label className="field">Choose PDF<input type="file" name="file" accept=".pdf,application/pdf" required/></label>
    <label className="field">Document kind<select name="kind"><option value="resume">Résumé</option><option value="research">Research</option></select></label>
    <div className="full-row"><button className="button primary" disabled={upload.isPending}>{upload.isPending?"Uploading…":"Upload PDF"}</button>{upload.error&&<Failure error={upload.error}/>}
      {upload.isSuccess&&<p className="saved-feedback" role="status">PDF uploaded. Review the extracted information below.</p>}</div>
  </form>
  <State query={documents}>{documents.data?.items.length?documents.data.items.map(row=><button type="button" className="record-row doc-row" onClick={()=>setSelected(row.id)} key={row.id} aria-pressed={selected===row.id}><span><strong>{row.filename}</strong><small>{words(row.kind)} · {date(row.created_at)}</small></span><span>{selected===row.id?"Reviewing":"Review"}</span></button>):<Empty title="No documents yet" body="Upload a résumé or research PDF to add reviewed evidence."/>}
    {(offset>0||documents.data?.next_offset!=null)&&<div className="pagination"><button className="button secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-10))}>Previous</button><button className="button secondary" disabled={documents.data?.next_offset==null} onClick={()=>setOffset(documents.data?.next_offset??0)}>Next</button></div>}</State>
  {selected&&<div className="stack-section"><State query={document}>{document.data&&<><h3>Review {document.data.filename}</h3>{document.data.facts.map(fact=><FactRow doc={selected} fact={fact} key={fact.id}/>)}{!document.data.facts.length&&<p>No facts were extracted for review.</p>}<details><summary>Extracted text</summary>{document.data.pages.map((p,i)=><p className="preline" key={i}>{p}</p>)}</details></>}</State></div>}
  </>;
}
export function ProjectForm(){
  const cache=useQueryClient();
  const mutation=useMutation({mutationFn:(body:Schema<"ProjectInput">)=>api<Schema<"DocumentView">>("profile/projects",json("POST",body)),onSuccess:()=>cache.invalidateQueries()});
  return <form className="form-grid" onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget);mutation.mutate({title:String(data.get("title")).trim(),description:String(data.get("description")).trim(),contribution_attested:data.has("attested")});}}>
    <label className="field full-row">Project title<input name="title" maxLength={120} required/></label><label className="field full-row">What did you build?<textarea name="description" maxLength={12000} required/></label>
    <label className="check-label full-row"><input type="checkbox" name="attested"/> I contributed to this work</label>
    <div className="full-row"><button className="button primary" disabled={mutation.isPending}>{mutation.isPending?"Saving…":"Add project"}</button>{mutation.isSuccess&&<p className="saved-feedback" role="status">Project added.</p>}{mutation.error&&<Failure error={mutation.error}/>}</div>
  </form>;
}
export function SkillEvidence({item}:{item:Schema<"EvidenceView">}){
  const cache=useQueryClient();
  const mutation=useMutation({mutationFn:(decision:"accepted"|"rejected")=>api("profile/evidence",json("PATCH",{evidence_id:item.id,decision})),onSuccess:()=>cache.invalidateQueries()});
  return <div className="review-row"><div><strong>{words(item.kind)}</strong><p>{item.provenance.quote||item.provenance.origin} · {words(item.state)}</p></div><div className="button-row"><button type="button" className="button secondary" disabled={mutation.isPending||item.state==="accepted"} onClick={()=>mutation.mutate("accepted")}>Accept evidence</button><button type="button" className="button secondary" disabled={mutation.isPending||item.state==="rejected"} onClick={()=>mutation.mutate("rejected")}>Reject</button></div>{mutation.error&&<Failure error={mutation.error}/>}</div>;
}
