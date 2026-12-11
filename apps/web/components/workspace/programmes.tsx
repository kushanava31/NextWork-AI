"use client";

import Link from "next/link";
import {useSearchParams} from "next/navigation";
import {useState} from "react";
import {externalUrl,type Page,type Schema,words} from "@/lib/api";
import {PageHeading} from "./shell";
import {Empty,State,useAPI} from "./state";

type Programme=Schema<"ProgrammeView">;
const categories=["research-internship","hackathon","technical-competition","fellowship","open-source","apprenticeship","graduate-program","off-campus","startup"] satisfies Programme["category"][];

export function Programmes({fixed}:{fixed?:Programme["category"]}){
  const params=useSearchParams();
  const initialCategory=params.get("category");
  const initial=categories.find(value=>value===initialCategory)??"";
  const [category,setCategory]=useState(initial);
  const selected=fixed??category;
  const [offset,setOffset]=useState(0);
  const query=new URLSearchParams({limit:"12",offset:String(offset)});
  if(selected)query.set("category",selected);
  const result=useAPI<Page<Programme>>(`programmes?${query}`);
  return <>
    <PageHeading title={fixed?words(fixed).replace(/^./,c=>c.toUpperCase()):"Organiser programmes"} description="Explore authorised research calls, fellowships, hackathons and other programmes open to applicants in India." action={<Link href="/app/discover" className="button secondary">Back to job discovery</Link>}/>
    <nav className="subnav" aria-label="Programme categories">{[["Hackathons","hackathons"],["Research internships","research"],["Competitions","competitions"],["Fellowships","fellowships"],["Open source","open-source"],["Apprenticeships","apprenticeships"]].map(([label,path])=><Link key={path} href={`/app/discover/${path}`}>{label}</Link>)}</nav>
    {!fixed&&<label className="field">Programme category<select value={category} onChange={event=>{setCategory(event.target.value);setOffset(0);}}>
      <option value="">All programmes</option>
      {categories.map(value=><option key={value} value={value}>{words(value)}</option>)}
    </select></label>}
    <State query={result}>
      {result.data?.items.length?<div className="listing-results">{result.data.items.map(item=><article className="notice stack-section" key={`${item.source_key}/${item.external_id}`}>
        <h2>{item.title}</h2><p>{item.organizer} · {words(item.category)} · {words(item.work_mode)}</p>
        <p>{item.locations.map(place=>place.name).join(", ")||"Location not stated"}</p>
        <p>{item.deadline?`Application deadline ${item.deadline}`:"Application deadline not stated"}{item.duration_weeks?` · ${item.duration_weeks} weeks`:""}</p>
        {(item.starts_on||item.ends_on)&&<p>Event dates {item.starts_on??"Unspecified"} to {item.ends_on??"Unspecified"}</p>}
        {[["Department",item.department],["Venue",item.venue],["Team size",item.team_size],["Stipend",item.stipend],["Published prizes",item.prizes],["Themes or research areas",item.themes?.join(", ")],["Required skills",item.required_skills?.join(", ")],["Required documents",item.required_documents?.join(", ")],["Contribution requirements",item.contribution_requirements?.join(", ")]].map(([label,value])=>value&&<p key={label}>{label} · {value}</p>)}
        {!!item.eligibility.length&&<><h3>Eligibility</h3><ul>{item.eligibility.map((entry,index)=><li key={index}>{entry}</li>)}</ul></>}
        {!!item.stages.length&&<><h3>Application stages</h3><ol>{item.stages.map((entry,index)=><li key={index}>{entry}</li>)}</ol></>}
        <div className="button-row">
          {externalUrl(item.source_url)&&<a className="text-link" href={item.source_url} target="_blank" rel="noreferrer">Original announcement</a>}
          {externalUrl(item.application_url)&&<a className="button secondary" href={item.application_url} target="_blank" rel="noreferrer">Open application</a>}
        </div>
      </article>)}</div>:<Empty title="No authorised programmes in this view" body="Programme coverage depends on organisers that have given permission to reuse their announcements."/>}
      <div className="pagination"><button type="button" className="button secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-12))}>Previous</button>
        <button type="button" className="button secondary" disabled={result.data?.next_offset==null} onClick={()=>setOffset(result.data?.next_offset??offset)}>Next</button></div>
    </State>
  </>;
}
