"use client";

import { useMutation,useQueryClient } from "@tanstack/react-query";
import { api,json,type Schema,words } from "@/lib/api";
import { Failure,State,useAPI } from "./state";

type Kind="opportunity"|"project"|"application";

import { useBetaEvent } from "./beta-events";

export function CareerFeedback({kind,id}:{kind:Kind;id:string}){
  const recordEvent=useBetaEvent();
  const path=`career/feedback/${kind}/${id}`;
  const current=useAPI<Schema<"FeedbackView">|null>(path);
  const cache=useQueryClient();
  const save=useMutation({
    mutationFn:(patch:Schema<"FeedbackPatch">)=>api(path,json("PATCH",patch)),
    onSuccess:async(_data, payload)=>{if(kind==="opportunity"&&payload.irrelevant===true)recordEvent("opportunity_dismissed");if(kind==="project"&&payload.saved===true)recordEvent("project_saved");await current.refetch();void cache.invalidateQueries({predicate:q=>String(q.queryKey[1]??"").startsWith("recommendations")});},
  });
  const remove=useMutation({mutationFn:()=>kind==="opportunity"?api(path,json("PATCH",{irrelevant:null,reason:null,missing_requirement:null,previously_unknown:null})):api(path,{method:"DELETE"}),onSuccess:async()=>{await current.refetch();void cache.invalidateQueries();}});
  const record=current.data?.payload;
  const title=kind==="opportunity"?"Recommendation feedback":kind==="project"?"Rate this project idea":"Optional application outcome";
  return <section className="workspace-panel stack-section"><h2>{title}</h2><State query={current}><form className="form-grid" key={current.data?.updated_at??"new"} onSubmit={event=>{
    event.preventDefault();
    const data=new FormData(event.currentTarget);
    const note=(name:string)=>String(data.get(name)??"").trim()||null;
    if(kind==="application")save.mutate({outcome:note("outcome") as Schema<"FeedbackPatch">["outcome"]});
    if(kind==="project")save.mutate({project_rating:data.get("rating")?Number(data.get("rating")):null,reason:note("reason")});
    if(kind==="opportunity")save.mutate({
      irrelevant:data.has("irrelevant"),previously_unknown:note("novelty")===null?null:data.get("novelty")==="yes",
      reason:note("reason"),missing_requirement:note("missing"),
    });
  }}>
  {kind==="opportunity"&&<>
    <label className="check-label"><input name="irrelevant" type="checkbox" defaultChecked={record?.irrelevant??false}/>Hide from my recommendations</label>
    <label className="field">Was this opportunity new to you?<select name="novelty" defaultValue={record?.previously_unknown==null?"":record.previously_unknown?"yes":"no"}><option value="">Prefer not to answer</option><option value="yes">Yes</option><option value="no">No</option></select></label>
    <label className="field">Missing requirement<textarea name="missing" maxLength={400} defaultValue={record?.missing_requirement??""}/></label>
  </>}
  {kind==="project"&&<label className="field">Usefulness<select name="rating" defaultValue={record?.project_rating??""}><option value="">No rating</option>{[1,2,3,4,5].map(n=><option key={n} value={n}>{n} / 5</option>)}</select></label>}
  {kind==="application"?<label className="field">Outcome you want to record<select name="outcome" defaultValue={record?.outcome??""}><option value="">Prefer not to answer</option>{["applied","interview","rejected","offer","withdrawn"].map(value=><option key={value} value={value}>{words(value)}</option>)}</select></label>:<label className="field">{kind==="project"?"Feedback":"Why was this unsuitable?"}<textarea name="reason" maxLength={400} defaultValue={record?.reason??""}/></label>}
  <div className="button-row"><button className="button secondary" disabled={save.isPending||remove.isPending}>Save feedback</button>{current.data&&<button className="button secondary" type="button" disabled={remove.isPending} onClick={()=>remove.mutate()}>Clear feedback</button>}</div>
  {(save.error||remove.error)&&<Failure error={save.error??remove.error}/>}
  {save.isSuccess&&<p role="status">Feedback saved to your account.</p>}
  </form></State></section>;
}
