"use client";

// Disclosure and tool-row anatomy adapted from Agent Elements GenericTool (21st.dev), MIT.
import { Collapsible } from "radix-ui";
import { ChevronRight,Terminal } from "lucide-react";
import { externalUrl,type Schema,words } from "@/lib/api";

export function ToolRow({observation}:{observation:Schema<"Observation">}){
  const status=observation.status==="running"?"Running":observation.status==="ok"?"Completed":"Error";
  return <Collapsible.Root className="tool-row">
    <Collapsible.Trigger className="tool-trigger"><Terminal size={16}/><strong>{words(observation.tool)}</strong><span className={`tag ${status==="Completed"?"success":status==="Error"?"warning":""}`}>{status}</span><ChevronRight size={16}/></Collapsible.Trigger>
    <Collapsible.Content className="tool-content">
      {observation.error&&<p role="alert">{observation.error.message}</p>}
      {observation.evidence.map((item,i)=>{
        const link=externalUrl(typeof item.source_url==="string"?item.source_url:typeof item.url==="string"?item.url:null);
        const title=[item.title,item.company,item.label,item.skill].find(value=>typeof value==="string");
        const summary=[item.excerpt,item.description,item.explanation,item.why].find(value=>typeof value==="string");
        return <div className="evidence-finding" key={i}>{typeof title==="string"&&<strong>{title}</strong>}{typeof summary==="string"&&<p>{summary}</p>}{link&&<a href={link} target="_blank" rel="noreferrer" className="text-link">Open source</a>}</div>;
      })}
      {!observation.error&&!observation.evidence.length&&<p>No citations in this step.</p>}
    </Collapsible.Content>
  </Collapsible.Root>;
}
