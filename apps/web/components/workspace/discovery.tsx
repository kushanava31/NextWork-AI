"use client";

import { useMutation,useQueryClient } from "@tanstack/react-query";
import { ArrowLeft,ArrowRight,ArrowUpRight,Bookmark,Search,ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter,useSearchParams } from "next/navigation";
import { useState } from "react";
import { api,date,externalUrl,json,postingHost,type Page,type Schema,words } from "@/lib/api";
import { useBetaEvent, useBetaView } from "./beta-events";
import { OpportunityJudgment } from "./beta-research";
import { CareerFeedback } from "./career-feedback";
import { usePreference } from "./persistent";
import { PageHeading } from "./shell";
import { Empty,Failure,State,useAPI,useDevice } from "./state";

type Listing=Schema<"OpportunitySummary">;
const cities=["bengaluru","hyderabad","pune","mumbai","delhi-ncr","chennai","kolkata","ahmedabad","other-india","remote-india"];
const stages=[["internship","Internships"],["fresher","Fresher"],["entry-level","Entry level"],["experienced","Experienced"]] as const;
const subRoutes=[["All","/app/discover"],["Internships","/app/discover/internships"],["Fresher jobs","/app/discover/fresher-jobs"],["Entry level","/app/discover/entry-level"],["Hackathons","/app/discover/hackathons"],["Research","/app/discover/research"],["Organiser programmes","/app/discover/programmes"]];
function Subnav({active}:{active:string}){return <nav aria-label="Opportunity categories" className="subnav">{subRoutes.map(([label,to])=><Link key={to} href={to} aria-current={active===label?"page":undefined}>{label}</Link>)}</nav>;}
function Save({id}:{id:string}){
  const record=useBetaEvent();
  const [items,setItems]=useDevice<string[]>("saved",[]);
  const path=`career/feedback/opportunity/${id}`;
  const current=useAPI<Schema<"FeedbackView">|null>(path);
  const cache=useQueryClient();
  const selected=current.data?.payload.saved??items.includes(id);
  const save=useMutation({mutationFn:(saved:boolean)=>api(path,json("PATCH",{saved})),onSuccess:async(_data,saved)=>{
    if(saved)record("opportunity_saved");
    if(items.includes(id)&&!saved)setItems(items.filter(x=>x!==id));
    await current.refetch();
    void cache.invalidateQueries({predicate:q=>String(q.queryKey[1]??"").startsWith("career/saved")});
  }});
  const label=selected?"Remove saved opportunity":"Save opportunity";
  return <><button className="icon-button" type="button" aria-label={label} aria-pressed={selected} title={label} disabled={save.isPending} onClick={()=>save.mutate(!selected)}><Bookmark size={17} fill={selected?"currentColor":"none"}/></button>{save.error&&<Failure error={save.error}/>}</>;

}
function ListingRow({row}:{row:Listing}){
  const record=useBetaEvent();
  const source=externalUrl(row.source_url);
  return <article className="listing-row">
    <span className="employer-symbol big">{row.company[0]??"N"}</span>
    <Link href={`/app/discover/${row.id}`} className="listing-text"><strong>{row.title}</strong><span>{row.company} · {row.location??"Location not provided"}</span><small>{words(row.work_mode)} · {row.stale?"Freshness needs review":`Seen ${date(row.last_seen_at)}`}</small></Link>
    {source&&<a className="icon-button source-link" href={source} target="_blank" rel="noreferrer" aria-label="Open original source" onClick={()=>record("source_opened")}><ArrowUpRight size={17}/></a>}
    <Save id={row.id}/>
  </article>;
}
export function Discovery({category}:{category:string}){
  const record=useBetaEvent();
  const params=useSearchParams();
  const router=useRouter();
  const title=category==="all"?"Discover opportunities":words(category).replace(/^./,c=>c.toUpperCase());
  const active=category==="all"?"All":title;
  const [saved,setSaved]=usePreference("saved_searches",[]);
  const [lastSearch,rememberSearch]=usePreference("last_search",null);
  const [mode,setMode]=useState("all");
  const [sort,setSort]=useState("recent");
  const employment=params.get("employment")??"";
  const host=params.get("host")??"";
  const freshOnly=params.get("fresh") === "yes";
  const base=category==="all"?"/app/discover":`/app/discover/${category}`;
  const q=params.get("q")??"";
  const city=params.get("location")??"";
  const stage=params.get("stage")??(category==="internships"?"internship":category==="fresher-jobs"?"fresher":category==="entry-level"||category==="jobs"?"entry-level":"");
  const status=params.get("status")??"active";
  const offset=Number(params.get("offset"))||0;
  const query=new URLSearchParams({limit:"12",offset:String(offset),status});
  if(q)query.set("q",q);
  if(city)query.set("location",city);
  if(stage)query.set("stage",stage);
  if(category==="hackathons")query.append("category","hackathon");
  if(category==="research")query.append("category","research-internship");
  const listing=useAPI<Page<Listing>>(`opportunities?${query}`);
  const page=listing.data?.items??[];
  const hosts=Array.from(new Set([host,...page.map(row=>postingHost(row.source_url))])).filter(Boolean).sort();
  const types=Array.from(new Set([employment,...page.map(row=>row.employment_type)])).filter(Boolean).sort();
  const visible=page.filter(row=>
    (mode==="all"||row.work_mode===mode)&&(!employment||row.employment_type===employment)&&
    (!host||postingHost(row.source_url)===host)&&(!freshOnly||!row.stale),
  );
  if(sort==="title")visible.sort((a,b)=>a.title.localeCompare(b.title));
  function navigate(values:Record<string,string>){const next=new URLSearchParams(params.toString());for(const [k,v] of Object.entries(values)){if(v)next.set(k,v);else next.delete(k);}const destination=`${base}${next.size?`?${next}`:""}`;rememberSearch(destination);router.push(destination);}
  const currentSearch=`${base}${params.size?`?${params}`:""}`;
  return <><PageHeading title={title} description="Search the authorized catalogue and check the original source. Coverage varies by employer and region."/><Subnav active={active}/>
    <form className="filter-bar" key={currentSearch} onSubmit={event=>{event.preventDefault();const form=new FormData(event.currentTarget);record("opportunity_search");navigate({q:String(form.get("q")??"").trim(),location:String(form.get("location")??""),stage:String(form.get("stage")??""),status:String(form.get("status")??"active"),offset:""});}}>
      <label className="field grow">Search roles<input name="q" maxLength={120} defaultValue={q} placeholder="Role or keyword"/></label>
      <label className="field">Location<select name="location" defaultValue={city}><option value="">All India</option>{cities.map(item=><option key={item} value={item}>{words(item)}</option>)}</select></label>
      <label className="field">Stage<select name="stage" defaultValue={stage}><option value="">Any stage</option>{stages.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
      <label className="field">Listing status<select name="status" defaultValue={status}><option value="active">Active</option><option value="all">All</option><option value="unavailable">Unavailable</option></select></label>
      <button className="button primary"><Search size={16}/>Search</button>
    </form>
    <div className="view-bar"><div className="button-row"><label>Mode on this page <select className="compact-input" value={mode} onChange={e=>setMode(e.target.value)}><option value="all">Any mode</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="on-site">On site</option></select></label><label>Sort this page <select className="compact-input" value={sort} onChange={event=>setSort(event.target.value)}><option value="recent">Recently seen</option><option value="title">Role title</option></select></label></div><button className="button secondary" aria-pressed={saved.includes(currentSearch)} onClick={()=>setSaved(saved.includes(currentSearch)?saved.filter(x=>x!==currentSearch):[...saved,currentSearch])}><Bookmark size={15}/>{saved.includes(currentSearch)?"Remove saved search":"Save search"}</button>{lastSearch&&lastSearch!==currentSearch&&<Link href={lastSearch} className="text-link">Resume last search</Link>}</div>
    <details className="workspace-panel discovery-advanced" open={employment||host||freshOnly?true:undefined}>
      <summary>More filters for this page</summary>
      <div className="filter-bar">
        <label className="field">Employment type<select value={employment} onChange={event=>navigate({employment:event.target.value})}><option value="">Any type</option>{types.map(type=><option key={type} value={type}>{words(type)}</option>)}</select></label>
        <label className="field">Original posting host<select value={host} onChange={event=>navigate({host:event.target.value})}><option value="">Any host</option>{hosts.map(domain=><option key={domain}>{domain}</option>)}</select></label>
        <label className="check-label"><input type="checkbox" checked={freshOnly} onChange={event=>navigate({fresh:event.target.checked?"yes":""})}/> Hide listings marked stale</label>
      </div>
    </details>
    <State query={listing}>
      {visible.length?<div className="listing-results" role="region" aria-label="Opportunity results">{visible.map(row=><ListingRow row={row} key={row.id}/>)}</div>:<Empty title="No matching opportunities" body="Try another keyword, location or stage, or clear the filters for this page."/>}
      <div className="pagination"><span>{visible.length} shown on this page</span><div className="button-row"><button className="button secondary" disabled={!offset} onClick={()=>navigate({offset:String(Math.max(0,offset-12))})}><ArrowLeft size={15}/> Previous</button><button className="button secondary" disabled={listing.data?.next_offset==null} onClick={()=>navigate({offset:String(listing.data?.next_offset??0)})}>Next <ArrowRight size={15}/></button></div></div>
    </State>
  </>;
}
function SavedRow({id}:{id:string}){
  const result=useAPI<Listing>(`opportunities/${id}`);
  return result.isPending?<div className="record-row" role="status">Loading saved opportunity…</div>:result.data?<ListingRow row={result.data}/>:<div className="record-row"><span>Saved opportunity is currently unavailable.</span><Save id={id}/></div>;
}
export function Saved(){
  const [localIds]=useDevice<string[]>("saved",[]);
  const [searches,saveSearches]=usePreference("saved_searches",[]);
  const [offset,setOffset]=useState(0);
  const saved=useAPI<Page<string>>(`career/saved?limit=10&offset=${offset}`);
  const ids=[...new Set([...(saved.data?.items??[]),...localIds.slice(offset,offset+10)])];
  return <><PageHeading title="Saved" description="New bookmarks are saved on your account. Saved searches stay on this device."/><section className="workspace-panel"><h2>Opportunities</h2><State query={saved}>{ids.length?ids.map(id=><SavedRow id={id} key={id}/>):<Empty title="Nothing saved" body="Bookmark a role to return to it here." href="/app/discover"/>}</State>{(offset>0||saved.data?.next_offset!=null||localIds.length>10)&&<div className="pagination"><button className="button secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-10))}>Previous</button><button className="button secondary" disabled={saved.data?.next_offset==null&&localIds.length<=offset+10} onClick={()=>setOffset(offset+10)}>Next</button></div>}</section><section className="workspace-panel stack-section"><h2>Saved searches</h2>{searches.length?searches.map(path=><div className="record-row" key={path}><Link className="text-link" href={path}>{new URLSearchParams(path.split("?")[1]).get("q")||words(path.split("?")[0].split("/").at(-1)??"Discover")}</Link><button className="button secondary" onClick={()=>saveSearches(searches.filter(x=>x!==path))}>Remove</button></div>):<p>Save a search from discovery to run it again.</p>}</section></>;
}

export function OpportunityDetail({id}:{id:string}){
  const record=useBetaEvent();
  const router=useRouter();
  const listing=useAPI<Schema<"OpportunityDetails">>(`opportunities/${id}`);
  const trust=useAPI<Schema<"Assessment">>(`opportunities/${id}/trust`);
  const ranking=useAPI<Schema<"Ranking">>(`recommendations?method=evidence&india_only=false&opportunity_id=${id}&limit=1`);
  const prepare=useMutation({mutationFn:()=>{
    const form=new FormData();form.set("opportunity_id",id);
    return api<Schema<"Application">>("applications",{method:"POST",body:form});
  },onSuccess:result=>{record("draft_created");router.push(`/app/applications/${result.id}`);}});
  const row=listing.data;
  const match=ranking.data?.results[0];
  useBetaView("recommendation_viewed",Boolean(match));
  const excluded=ranking.data?.excluded[0];
  const source=externalUrl(row?.application_url??row?.source_url);
  return <State query={listing}>{row&&<>
    <Link className="text-link back-link" href="/app/discover"><ArrowLeft size={15}/> Back to discovery</Link>
    <PageHeading title={row.title} description={`${row.company} · ${row.location??"Location not provided"} · ${words(row.work_mode)}`} action={<div className="button-row"><Save id={row.id}/>{source&&<a href={source} className="button secondary" target="_blank" rel="noreferrer" onClick={()=>record("source_opened")}>Original application <ArrowUpRight size={16}/></a>}<button className="button primary" disabled={prepare.isPending||row.status!=="active"} onClick={()=>prepare.mutate()}>{prepare.isPending?"Preparing…":"Prepare application"}</button></div>}/>
    {prepare.error&&<Failure error={prepare.error}/>}
    <div className="button-row stack-section"><Link className="text-link" href={`/app/resumes?opportunity=${id}`}>Adapt a résumé</Link><Link className="text-link" href={`/app/interviews?opportunity=${id}`}>Prepare for an interview</Link></div>
    <div className="detail-grid">
      <div><section className="workspace-panel"><h2>Role details</h2>
        <p className="preline">{row.description||"No description was provided."}</p>
        <hr/><h3>Compensation</h3>{row.compensation.length?row.compensation.map((c,i)=><p key={i}>{c.description||[c.currency,c.minimum,c.maximum,c.interval].filter(Boolean).join(" ")||"Amount not provided"}</p>):<p>Not provided by the source.</p>}
        <hr/><h3>Eligibility and experience</h3><p>{row.required_experience||"Experience not specified."}</p>{row.eligibility_requirements.map(item=><p key={item}>{item}</p>)}
      </section><section className="workspace-panel stack-section"><h2>Source attribution</h2>{row.sources.map(item=><div className="record-row" key={item.source_url}><span><strong>{item.provider} · {item.board}</strong><small>Seen {date(item.last_seen_at)}</small></span>{externalUrl(item.source_url)&&<a href={externalUrl(item.source_url)!} target="_blank" rel="noreferrer" className="text-link">View source <ArrowUpRight size={15}/></a>}</div>)}</section><CareerFeedback kind="opportunity" id={id}/><OpportunityJudgment id={id}/></div>
      <div><section className="workspace-panel"><h2>Evidence of fit</h2><State query={ranking}>{match?<><p><strong>{Math.round(match.relevance_score)} / 100 relevance</strong> · {words(match.eligibility)}</p><p>Matching skills: {match.matching_skills.join(", ")||"None identified"}.</p><p>Skills without reviewed evidence: {match.missing_skills.join(", ")||"None identified"}.</p><p>Matching preferred skills: {match.matching_preferred_skills?.join(", ")||"None identified"}.</p>{match.factors.map(factor=><p key={factor.factor}>{factor.explanation} Contribution {Math.round(100*factor.contribution)} points.</p>)}{match.constraints.filter(item=>item.state==="unknown").map(item=><p key={item.constraint}><strong>{item.constraint}</strong> · {item.explanation}</p>)}{match.project_evidence.map((item,i)=><p key={i}>{item.project} · {item.skill}</p>)}</>:excluded?<>{excluded.constraints.filter(item=>item.state==="unmet"||item.state==="unknown").map(item=><p key={item.constraint}><strong>{item.constraint}</strong> · {item.explanation}</p>)}</>:<p>Evidence of fit is unavailable for this listing.</p>}</State></section>
      <section className="workspace-panel stack-section"><h2><ShieldCheck size={18}/> Trust and completeness</h2><State query={trust}>{trust.data&&[...trust.data.trust,...trust.data.quality].map(f=>{const url=externalUrl(f.source.url);return <div className="evidence-finding" key={f.check_id}><span className={`tag ${f.result==="warning_detected"?"warning":""}`}>{words(f.result)}</span><p>{f.explanation}</p>{url&&<a className="text-link" href={url} target="_blank" rel="noreferrer">Evidence <ArrowUpRight size={13}/></a>}</div>;})}</State></section></div>
    </div>
  </>}</State>;
}
