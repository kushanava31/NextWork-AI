"use client";

import { useBetaView } from "./beta-events";
import { useMutation,useQueryClient } from "@tanstack/react-query";
import { ArrowRight,Terminal } from "lucide-react";
import Link from "next/link";
import { useRouter,useSearchParams } from "next/navigation";
import { useEffect,useState } from "react";
import { APIError,api,date,externalUrl,json,type Page,type Schema,words } from "@/lib/api";
import { makeParser } from "@/lib/sse";
import { ToolRow } from "@/components/registry/tool-row";
import { usePreference } from "./persistent";
import { PageHeading } from "./shell";
import { Empty,Failure,State,useAPI } from "./state";

const prompts=["Find internships in Bengaluru","Review my skill gaps for a backend role","Find projects that could improve my portfolio"];
function Composer({previous,onRun,initialGoal}:{previous?:string;onRun:(runId:string)=>void;initialGoal?:string}){
  const search=useSearchParams();
  const [goal,setGoal]=useState(initialGoal??search.get("goal")?.slice(0,1500)??"");
  const [preferred]=usePreference("conversation_mode","local");
  const [override,setMode]=useState<"local"|"model"|null>(null);
  const mode=override??preferred;
  const [consent,setConsent]=useState(false);
  const cache=useQueryClient();
  const mutation=useMutation({
    mutationFn:()=>api<Schema<"Accepted">>("agent/runs",json("POST",{goal:goal.trim(),previous_run_id:previous,approve_provider:mode==="model"&&consent,mode})),
    onSuccess:result=>{setConsent(false);cache.invalidateQueries();onRun(result.run_id);},
  });
  return <form className="agent-form workspace-panel" onSubmit={event=>{event.preventDefault();if((mode==="local"||consent)&&goal.trim())mutation.mutate();}}>
    <div className="suggestion-row">{prompts.map(prompt=><button className="button secondary" type="button" onClick={()=>setGoal(prompt)} key={prompt}>{prompt}</button>)}</div>
    <label className="field">{previous?"Follow-up question":"What would you like to investigate?"}<textarea value={goal} onChange={event=>setGoal(event.target.value)} required maxLength={1500} placeholder="Search for roles or ask about your evidence…"/></label>
    <label className="field">Research mode<select value={mode} onChange={event=>{setMode(event.target.value==="model"?"model":"local");setConsent(false);}}>
      <option value="local">Local workflow</option><option value="model">Configured hosted model</option>
    </select></label>
    {mode==="model"&&<label className="check-label"><input type="checkbox" checked={consent} onChange={event=>setConsent(event.target.checked)}/> I approve sending this goal and the required context to the configured model provider.</label>}
    <div className="button-row"><button className="button primary" disabled={!goal.trim()||(mode==="model"&&!consent)||mutation.isPending}>{mutation.isPending?"Starting…":previous?"Send follow-up":"Start research"} <ArrowRight size={16}/></button><Link className="text-link" href="/app/career/profile">Manage documents</Link></div>
    {mutation.error instanceof APIError&&mutation.error.status===503?<Empty title="Assistant unavailable" body="Try Local workflow. Hosted mode requires a configured provider, spending cap and operator approval." href="/app/discover"/>:mutation.error&&<Failure error={mutation.error}/>}
  </form>;
}
export function AgentHome(){
  const router=useRouter();
  const history=useAPI<Page<Schema<"RunSummary">>>("agent/runs?limit=20");
  return <><PageHeading title="Career assistant" description="Research an opportunity or a career question. Review the tools and sources behind each result."/><div className="detail-grid"><Composer onRun={id=>router.push(`/app/agent/${id}`)}/><section className="workspace-panel"><h2>Recent conversations</h2><State query={history}>{history.data?.items.length?history.data.items.map(item=><Link className="record-row" key={item.run_id} href={`/app/agent/${item.run_id}`}><span><strong>{item.previous_run_id?"Follow-up research":"Research turn"}</strong><small>{date(item.started_at)}</small></span><span className="tag">{words(item.status)}</span></Link>):<Empty title="No research turns yet" body="Start a new turn to explore the catalogue or review your profile evidence."/>}</State></section></div></>;
}

type EventData={step?:number;tool?:string;attempt?:number};
export function AgentConversation({id}:{id:string}){
  const router=useRouter();
  const [trace,setTrace]=useState<Record<number,Schema<"Observation">>>({});
  const [final,setFinal]=useState<Schema<"RunView">|null>(null);
  const [error,setError]=useState<unknown>(null);
  const [epoch,setEpoch]=useState(0);
  const cache=useQueryClient();
  const cancel=useMutation({mutationFn:()=>api(`agent/runs/${id}/cancel`,{method:"POST"}),onSuccess:()=>{void persisted.refetch();}});
  const remove=useMutation({mutationFn:()=>api(`agent/runs/${id}`,{method:"DELETE"}),onSuccess:()=>{void cache.invalidateQueries();router.replace("/app/agent");}});
  const persisted=useAPI<Schema<"RunView">>(`agent/runs/${id}`);
  useBetaView("agent_completed", (final??persisted.data)?.status==="completed");
  useEffect(()=>{
    const controller=new AbortController();let cursor=0;
    async function listen(){
      let ended=false;
      for(let attempt=0;attempt<5&&!ended&&!controller.signal.aborted;attempt++){
        try{
          const response=await fetch(`/api/backend/agent/runs/${id}/events`,{headers:cursor?{"Last-Event-ID":String(cursor)}:{},signal:controller.signal});
          if(!response.ok)throw new APIError(response.status,"The execution stream is unavailable.");
          if(!response.body)throw new Error("The execution stream is unavailable.");
          const read=response.body.getReader(),decoder=new TextDecoder();
          const parse=makeParser(frame=>{
            if(frame.id!==undefined&&frame.id<=cursor)return;
            if(frame.id!==undefined)cursor=frame.id;
            if(frame.event==="run_finished"){setFinal(frame.data as Schema<"RunView">);ended=true;}
            if(frame.event==="tool_finished"){
              const item=frame.data as Schema<"Observation">;setTrace(current=>({...current,[item.step]:item}));
            }
            if(frame.event==="tool_started"){
              const step=frame.data as EventData;
              if(typeof step.step==="number"&&step.tool)setTrace(current=>({...current,[step.step!]:{step:step.step!,tool:step.tool!,attempt:step.attempt??1,status:"running",insight:{},evidence:[],model_data:{}}}));
            }
          });
          while(!ended){const {done,value}=await read.read();if(done)break;parse(decoder.decode(value,{stream:true}));}
          await read.cancel().catch(()=>{});
        }catch(exception){
          if(controller.signal.aborted)return;
          if(exception instanceof APIError&&exception.status<500){setError(exception);return;}
          if(attempt===4){setError(exception);return;}
        }
        if(!ended&&!controller.signal.aborted)await new Promise(resolve=>setTimeout(resolve,500*(attempt+1)));
      }
      if(!ended&&!controller.signal.aborted)setError(new Error("Live updates paused. Reconnect to resume."));
    }
    void listen();
    return()=>controller.abort();
  },[id,epoch]);
  const result=final??persisted.data;
  const visible=Object.values(trace).length?Object.values(trace):result?.observations??[];
  return <><Link href="/app/agent" className="text-link back-link">Back to conversations</Link><PageHeading title="Research conversation" description="Tool activity and evidence from your research turn." action={<Link className="button secondary" href="/app/agent">New conversation</Link>}/>
    <div className="detail-grid"><div><section className="workspace-panel"><h2><Terminal size={17}/> Tool activity</h2>
      {visible.length?visible.map(item=><ToolRow key={item.step} observation={item}/>):<p role="status">{result?.status==="running"?"Waiting for the first tool event…":"No tool events available."}</p>}
      {error != null&&<Failure error={error} retry={()=>{setError(null);setEpoch(value=>value+1);void persisted.refetch();}}/>}
    </section><section className="workspace-panel stack-section"><h2>Result</h2>
      {result?<><span className="tag">{words(result.status)}</span>{result.summary&&<p className="preline">{result.summary}</p>}{result.error&&<p className="error-text">{result.error.message}</p>}
        <p>{result.model_calls} model requests · {result.usage.input_tokens} input tokens · {result.usage.output_tokens} output tokens{result.estimated_usd!=null?` · Estimated US$${result.estimated_usd}`:""}</p>
        {!result.usage.complete&&<p>Provider accounting is incomplete for this turn.</p>}
        {result.status==="running"?<button type="button" className="button secondary" disabled={cancel.isPending} onClick={()=>cancel.mutate()}>Cancel turn</button>:<button type="button" className="button secondary" disabled={remove.isPending} onClick={()=>{if(window.confirm("Remove this conversation turn and its tool history?"))remove.mutate();}}>Remove turn</button>}
        {cancel.error&&<Failure error={cancel.error}/>}
        {remove.error&&<Failure error={remove.error}/>}
        <ResultEvidence observations={result.observations??[]}/>
      </>:<p>Waiting for execution results.</p>}
    </section></div>
    <div>{result&&(["completed","partial","failed","cancelled"].includes(result.status))?<Composer key={result.status} previous={id} initialGoal={result.status==="failed"||result.status==="cancelled"?result.goal??undefined:undefined} onRun={run=>router.push(`/app/agent/${run}`)}/>:<Empty title="Follow-up" body="Once a turn completes with a result, you can ask a follow-up here."/>}</div></div>
  </>;
}

function ResultEvidence({observations}:{observations:Schema<"Observation">[]}){
  const listings=new Map<string,{id:string;title:string;company:string;source:string|null;score:number|null}>();
  for(const observation of observations){
    for(const row of observation.evidence??[]){
      if(typeof row.id!=="string"||typeof row.title!=="string"||typeof row.company!=="string")continue;
      const current=listings.get(row.id);
      listings.set(row.id,{id:row.id,title:row.title,company:row.company,
        source:externalUrl(typeof row.source_url==="string"?row.source_url:null)??current?.source??null,
        score:typeof row.score==="number"?row.score:current?.score??null});
    }
  }
  return <>
    {listings.size>0&&<div className="table-scroll">
      <table><caption>Opportunities in the final evidence</caption><thead><tr><th>Opportunity</th><th>Company</th><th>Relevance</th><th>Source</th></tr></thead>
        <tbody>{Array.from(listings.values()).map(row=><tr key={row.id}><td>{row.title}</td><td>{row.company}</td><td>{row.score??"Unranked"}</td><td>{row.source?<a href={row.source} target="_blank" rel="noreferrer" className="text-link">Original source</a>:"Unavailable"}</td></tr>)}</tbody>
      </table>
    </div>}
    {observations.filter(row=>row.tool==="prepare_interview"||row.tool==="prepare_application_draft").map(row=><article className="notice" key={row.step}>
      {row.tool==="prepare_interview"?<><h3>Practice questions</h3><p>Generated practice. The employer did not provide these questions.</p>
      <ul>{Array.isArray(row.insight?.questions)&&row.insight.questions.filter((value):value is string=>typeof value==="string").map(question=><li key={question}>{question}</li>)}</ul>
      {!Array.isArray(row.insight?.questions)||!row.insight.questions.length?<p>No source-backed topics were available.</p>:null}</>:<>
      <h3>Application draft for review</h3><p>{typeof row.insight?.draft==="string"?row.insight.draft:"There was not enough reviewed project evidence to draft a truthful answer."}</p>
      <p>This preview has not been submitted or saved as an application.</p></>}
    </article>)}
  </>;
}
