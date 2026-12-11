"use client";

import { useCallback, useEffect, useRef } from "react";
import { api, json } from "@/lib/api";
import { useAPI } from "./state";

export function useBetaEvent(){
  const consent=useAPI<{enabled:boolean}>("beta/analytics");
  const enabled=consent.data?.enabled===true;
  const sent=useRef(new Set<string>());
  return useCallback((event:string)=>{
    if(!enabled)return;
    const key=`${new Date().toISOString().slice(0,10)}:${event}`;
    if(sent.current.has(key))return;
    sent.current.add(key);
    void api("beta/events",{...json("POST",{event}),keepalive:true}).catch(()=>sent.current.delete(key));
  },[enabled]);
}

export function useBetaView(event:string, ready=true){
  const record=useBetaEvent();
  useEffect(()=>{if(ready)record(event);},[event,ready,record]);
}

