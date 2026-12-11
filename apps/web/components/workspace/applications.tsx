"use client";

import { useBetaEvent } from "./beta-events";
import { useMutation,useQueryClient } from "@tanstack/react-query";
import { createColumnHelper,flexRender,getCoreRowModel,useReactTable } from "@tanstack/react-table";
import { ArrowLeft,ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api,date,externalUrl,json,postingHost,type Page,type Schema,words } from "@/lib/api";
import { CareerFeedback } from "./career-feedback";
import { MessageComposer } from "./product-tools";
import { usePreference } from "./persistent";
import { PageHeading } from "./shell";
import { Empty,Failure,State,useAPI } from "./state";

type Entry=Schema<"HistoryEntry">;
const label=(state:string)=>({reported:"Applicant-reported",manual:"Manual draft",unknown:"Submission unknown"}[state]??words(state));
const column=createColumnHelper<Entry>();
const columns=[
  column.accessor("job_title",{header:"Role",cell:ctx=><Link className="text-link" href={`/app/applications/${ctx.row.original.id}`}>{ctx.getValue()}</Link>}),
  column.accessor("employer",{header:"Employer"}),
  column.accessor("state",{header:"Status",cell:ctx=><span className={`tag ${ctx.getValue()==="unknown"?"warning":""}`}>{label(ctx.getValue())}</span>}),
  column.accessor("updated_at",{header:"Updated",cell:ctx=>date(ctx.getValue())}),
];
function ApplicationTable({rows}:{rows:Entry[]}){
  const table=useReactTable({data:rows,columns,getCoreRowModel:getCoreRowModel()});
  return <div className="table-scroll" tabIndex={0} aria-label="Scrollable application table"><table className="data-table"><caption className="sr-only">Recent applications</caption><thead>{table.getHeaderGroups().map(group=><tr key={group.id}>{group.headers.map(header=><th scope="col" key={header.id}>{flexRender(header.column.columnDef.header,header.getContext())}</th>)}</tr>)}</thead>
    <tbody>{table.getRowModel().rows.map(row=><tr key={row.id}>{row.getVisibleCells().map(cell=><td key={cell.id}>{flexRender(cell.column.columnDef.cell,cell.getContext())}</td>)}</tr>)}</tbody></table></div>;
}
export function Applications(){
  const [view,setView]=useState("table"),[filter,setFilter]=useState(""),[offset,setOffset]=useState(0);
  const [status,setStatus]=usePreference("application_status","all");
  const [host,setHost]=useState(""),[start,setStart]=useState("");
  const applications=useAPI<Page<Entry>>(`applications?limit=20&offset=${offset}`);
  const states=["manual","reported","paused","preview","approved","submitting","submitted","unknown"];
  const page=applications.data?.items??[];
  const hosts=Array.from(new Set([host,...page.map(item=>postingHost(item.application_url))])).filter(Boolean).sort();
  const startOfDay=start?Date.parse(`${start}T00:00:00+05:30`):null;
  const rows=page.filter(item=>
    (status==="all"||status===item.state)&&`${item.employer} ${item.job_title}`.toLowerCase().includes(filter.trim().toLowerCase())&&
    (!host||postingHost(item.application_url)===host)&&(startOfDay===null||Date.parse(item.updated_at)>=startOfDay),
  );
  return <><PageHeading title="Applications" description="Review drafts and keep your application reports separate from employer confirmations." action={<Link href="/app/discover" className="button primary">Find opportunities</Link>}/>
    <div className="filter-bar"><label className="field grow">Company or role on this page<input value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Filter applications"/></label>
    <label className="field">State on this page<select value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All states</option>{states.map(s=><option value={s} key={s}>{label(s)}</option>)}</select></label>
    <label className="field">Application host<select value={host} onChange={e=>setHost(e.target.value)}><option value="">Any host</option>{hosts.map(domain=><option key={domain}>{domain}</option>)}</select></label>
    <label className="field">Updated since (IST)<input type="date" value={start} onChange={e=>setStart(e.target.value)}/></label>
    <div className="button-row" aria-label="Application view"><button className="button secondary" aria-pressed={view==="table"} onClick={()=>setView("table")}>Table</button><button className="button secondary" aria-pressed={view==="kanban"} onClick={()=>setView("kanban")}>Kanban</button></div></div>
    <State query={applications}>{rows.length?(view==="table"?<ApplicationTable rows={rows}/>:<div className="kanban">{states.filter(state=>rows.some(row=>row.state===state)).map(state=><section className="workspace-panel" key={state}><h2>{label(state)}</h2>{rows.filter(row=>row.state===state).map(row=><Link href={`/app/applications/${row.id}`} className="record-row" key={row.id}><span><strong>{row.job_title}</strong><small>{row.employer} · {date(row.updated_at)}</small></span></Link>)}</section>)}</div>):<Empty title="No applications match" body="Find an opportunity and prepare a draft, or clear your current filters." href="/app/discover" label="Browse opportunities"/>}
    <div className="pagination"><span>{rows.length} shown</span><div className="button-row"><button className="button secondary" disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-20))}>Previous</button><button className="button secondary" disabled={applications.data?.next_offset==null} onClick={()=>setOffset(applications.data?.next_offset??0)}>Next</button></div></div></State>
  </>;
}
export function ApplicationDetail({id}:{id:string}){
  const record=useBetaEvent();
  const cache=useQueryClient();
  const [approvedDigest,setApprovedDigest]=useState<string>();
  const [reportedDigest,setReportedDigest]=useState<string>();
  const [reviewOpen,setReviewOpen]=useState(false);
  const application=useAPI<Schema<"Application">>(`applications/${id}`);
  const approval=useAPI<Schema<"Application">>(`approval-requests/${id}`,reviewOpen);
  const notices=useAPI<Page<Schema<"NotificationView">>>("notifications?limit=30");
  const docs=useAPI<Page<Schema<"DocumentSummary">>>("documents?limit=25");
  const row=application.data;
  const approvalDigest=approval.data?.state==="preview"&&approval.data.digest===row?.digest?row.digest:undefined;
  const reported=Boolean(row&&reportedDigest===row.digest);
  const approved=Boolean(approvalDigest&&approvedDigest===approvalDigest);
  const resetReview=()=>{setApprovedDigest(undefined);setReportedDigest(undefined);cache.invalidateQueries();};
  const mutation=useMutation({mutationFn:({kind,digest}:{kind:"approval"|"manual";digest:string})=>api<Schema<"Application">>(
    kind==="approval"?`approval-requests/${id}/approve`:`applications/${id}/manual-submission`,
    json("POST",{reviewed_digest:digest})),onSuccess:(_result, variables)=>{if(variables.kind==="manual")record("application_reported");resetReview();},
  });
  const update=useMutation({mutationFn:(data:FormData)=>api<Schema<"Application">>("applications",{method:"POST",body:data}),onSuccess:resetReview});
  const source=externalUrl(row?.preview.target.application_url);
  return <State query={application}>{row&&<>
    <Link className="text-link back-link" href="/app/applications"><ArrowLeft size={15}/> All applications</Link>
    <PageHeading title={row.preview.target.job_title} description={row.preview.target.employer} action={source&&<a href={source} target="_blank" rel="noreferrer" className="button primary">Open employer application <ArrowUpRight size={16}/></a>}/>
    <div className="detail-grid"><section className="workspace-panel"><h2>Application preview</h2><p><span className={`tag ${row.state==="unknown"?"warning":""}`}>{label(row.state)}</span> · Updated {date(row.updated_at)}</p>
      {row.preview.issues.map(issue=><p className="inset-note" key={issue}>{issue}</p>)}
      {row.issue&&<p className="inset-note">{row.issue}</p>}
      <h3>Reviewed answers</h3>
      {row.preview.answers.length?row.preview.answers.map((answer,i)=><div className="evidence-finding" key={i}><strong>{answer.label}</strong><p>{answer.value}</p></div>):<p>No draft answers are saved.</p>}
      <h3>Résumé version</h3><p>{row.preview.resume?row.preview.resume.filename:"Original PDF not attached."}</p>
      {row.state==="manual"&&!!docs.data?.items.length&&<form className="form-grid" onSubmit={event=>{event.preventDefault();const data=new FormData(event.currentTarget);const file=data.get("resume");if(file instanceof File&&!file.size)data.delete("resume");data.set("opportunity_id",row.preview.target.opportunity_id);update.mutate(data);}}>
        <label className="field">Résumé document<select required name="resume_id"><option value="">Choose reviewed résumé</option>{docs.data.items.filter(doc=>doc.kind==="resume").map(doc=><option key={doc.id} value={doc.id}>{doc.filename}</option>)}</select></label>
        <label className="field">Original PDF for older uploads<input type="file" name="resume" accept=".pdf,application/pdf"/></label>
        <button className="button secondary" disabled={update.isPending}>Update draft résumé</button>{update.error&&<Failure error={update.error}/>}</form>}
      <p className="inset-note">{row.receipt?`Receipt: ${row.receipt}`:"No employer confirmation recorded."}</p>
    </section><div><section className="workspace-panel"><h2>Review and approval</h2>
      <button className="button secondary" onClick={()=>{setReviewOpen(!reviewOpen);setApprovedDigest(undefined);}}>{reviewOpen?"Hide approval review":"Review approval request"}</button>
      {reviewOpen&&<State query={approval}>{approval.data&&<p className="inset-note">{approval.data.preview.target.mode==="manual"?"This application uses the employer’s site. Automated submission approval is unavailable.":`Approval state: ${label(approval.data.state)}`}</p>}</State>}
      {approvalDigest&&reviewOpen&&<><label className="check-label"><input type="checkbox" onChange={event=>setApprovedDigest(event.target.checked?approvalDigest:undefined)} checked={approved}/>I have checked this exact draft.</label><button className="button primary" disabled={!approved||mutation.isPending} onClick={()=>mutation.mutate({kind:"approval",digest:approvalDigest})}>Approve reviewed draft</button></>}
      {approval.data?.state==="preview"&&reviewOpen&&!approvalDigest&&<p role="status">The draft has changed. Reload this page and review the updated preview.</p>}
      {row.state==="manual"&&<div className="stack-section"><h3>Record an application you submitted</h3><label className="check-label"><input type="checkbox" checked={reported} onChange={event=>setReportedDigest(event.target.checked?row.digest:undefined)}/> I submitted this application on the employer site.</label><button className="button primary" disabled={!reported||mutation.isPending} onClick={()=>mutation.mutate({kind:"manual",digest:row.digest})}>{mutation.isPending?"Recording…":"Record manual submission"}</button></div>}
      {mutation.error&&<Failure error={mutation.error}/>}</section>
      <CareerFeedback kind="application" id={id}/><MessageComposer id={id}/><section className="workspace-panel stack-section"><h2>Recruitment signals</h2><State query={notices}>{notices.data?.items.some(n=>n.data.application_id===id)?notices.data.items.filter(n=>n.data.application_id===id).map((n,i)=><div className="record-row" key={i}><span>{words(n.kind)}</span><small>{date(n.created_at)}</small></div>):<p>No linked signals in the recent notification window.</p>}</State></section></div>
    </div>
  </>}</State>;
}
