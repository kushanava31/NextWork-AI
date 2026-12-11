"use client";

import { useMutation,useQueryClient } from "@tanstack/react-query";
import { api,json } from "@/lib/api";
import { Failure,useAPI } from "./state";

export type Item<T>={key:string;data:T;updated_at:string};
type Preferences={
  saved_searches:string[];
  last_search:string|null;
  milestones:string[];
  onboarding:string;
  application_status:string;
  notifications:string;
  quiet_start:number;
  quiet_end:number;
  conversation_mode:"local"|"model";
};
const path="workspace/items/preferences";

export function usePreference<K extends keyof Preferences>(field:K,fallback:Preferences[K]){
  const current=useAPI<Item<Partial<Preferences>>[]>(path);
  const cache=useQueryClient();
  const write=useMutation({
    mutationFn:(value:Preferences[K])=>api(`${path}/main`,json("PUT",{[field]:value})),
    onSuccess:()=>cache.invalidateQueries({predicate:q=>q.queryKey[1]===path}),
  });
  return [current.data?.find(row=>row.key==="main")?.data[field]??fallback,write.mutate,write] as const;
}

export function WorkspacePreferences(){
  const [delivery,setDelivery,notify]=usePreference("notifications","all");
  const [start,setStart,quietStart]=usePreference("quiet_start",22);
  const [end,setEnd,quietEnd]=usePreference("quiet_end",8);
  const [mode,setMode,conversation]=usePreference("conversation_mode","local");
  const problem=notify.error||quietStart.error||quietEnd.error||conversation.error;
  return <section className="workspace-panel stack-section"><h2>Workspace preferences</h2><div className="form-grid">
    <label className="field">New notifications<select value={delivery} onChange={event=>setDelivery(event.target.value)}><option value="all">All</option><option value="important">Recruitment and reminders</option><option value="mute">Pause new notifications</option></select></label>
    <label className="field">Quiet hours start (India, 0–23)<input type="number" min={0} max={23} key={start} defaultValue={start} onBlur={event=>{if(event.target.validity.valid&&event.target.value)setStart(Number(event.target.value));}}/></label>
    <label className="field">Quiet hours end (India, 0–23)<input type="number" min={0} max={23} key={end} defaultValue={end} onBlur={event=>{if(event.target.validity.valid&&event.target.value)setEnd(Number(event.target.value));}}/></label>
    <label className="field">Preferred research mode<select value={mode} onChange={event=>setMode(event.target.value==="model"?"model":"local")}><option value="local">Local workflow</option><option value="model">Configured hosted model</option></select></label>
  </div>{problem&&<Failure error={problem}/>}</section>;
}
