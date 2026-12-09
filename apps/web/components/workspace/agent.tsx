"use client";

import { useMutation,useQueryClient } from "@tanstack/react-query";
import { ArrowRight,Terminal } from "lucide-react";
import Link from "next/link";
import { useRouter,useSearchParams } from "next/navigation";
import { useEffect,useState } from "react";
import { APIError,api,date,json,type Page,type Schema,words } from "@/lib/api";
import { makeParser } from "@/lib/sse";
import { ToolRow } from "@/components/registry/tool-row";
import { PageHeading } from "./shell";
import { Empty,Failure,State,useAPI } from "./state";

const prompts=["Find internships in Bengaluru","Review my skill gaps for a backend role","Find projects that could improve my portfolio"];
function Composer({previous,onRun}:{previous?:string;onRun:(runId:string)=>void}){
  const search=useSearchParams();
  const [goal,setGoal]=useState(search.get("goal")?.slice(0,1500)??"");
  const [consent,setConsent]=useState(false);
  const cache=useQueryClient();
  const mutation=useMutation({
    mutationFn:()=>api<Schema<"Accepted">>("agent/runs",json("POST",{goal:goal.trim(),previous_run_id:previous,approve_provider:true})),
    onSuccess:result=>{setConsent(false);cache.invalidateQueries();onRun(result.run_id);},
  });
  return <form className="agent-form workspace-panel" onSubmit={event=>{event.preventDefault();if(consent&&goal.trim())mutation.mutate();}}>
    <div className="suggestion-row">{prompts.map(prompt=><button className="button secondary" type="button" onClick={()=>setGoal(prompt)} key={prompt}>{prompt}</button>)}</div>
    <label className="field">{previous?"Follow-up question":"What would you like to investigate?"}<textarea value={goal} onChange={event=>setGoal(event.target.value)} required maxLength={1500} placeholder="Search for roles or ask about your evidence…"/></label>
    <label className="check-label"><input type="checkbox" checked={consent} onChange={event=>setConsent(event.target.checked)}/> I approve sending the context required for this turn to the configured model provider.</label>
    <div className="button-row"><button className="button primary" disabled={!goal.trim()||!consent||mutation.isPending}>{mutation.isPending?"Starting…":previous?"Send follow-up":"Start research"} <ArrowRight size={16}/></button><Link className="text-link" href="/app/career/profile">Manage documents</Link></div>
    {mutation.error instanceof APIError&&mutation.error.status===503?<Empty title="Assistant unavailable" body="The server needs a configured reasoning provider. You can still search opportunities and use the career intelligence pages." href="/app/discover"/>:mutation.error&&<Failure error={mutation.error}/>}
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
  const persisted=useAPI<Schema<"RunView">>(`agent/runs/${id}`);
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
      {result?<><span className="tag">{words(result.status)}</span>{result.summary&&<p className="preline">{result.summary}</p>}{result.error&&<p className="error-text">{result.error.message}</p>}</>:<p>Waiting for execution results.</p>}
    </section></div>
    <div>{result&&(result.status==="completed"||result.status==="partial")?<Composer previous={id} onRun={run=>router.push(`/app/agent/${run}`)}/>:<Empty title="Follow-up" body="Once a turn completes with a result, you can ask a follow-up here."/>}</div></div>
  </>;
}
