"use client";

import {useState, type FormEvent} from "react";
import {useQueryClient} from "@tanstack/react-query";
import {api,date,externalUrl,json,type Schema,words} from "@/lib/api";
import {PageHeading} from "./shell";
import {Empty,Failure,State,useAPI} from "./state";

type Decision=Schema<"PermissionDecision">["status"];
type Board=Schema<"SourceRecord">;
type Coverage=Schema<"SourceCoverage">;

function ProgrammeSourceForm({board}:{board?:Board}){
  const client=useQueryClient();
  const [failure,setFailure]=useState<unknown>(null);
  const [busy,setBusy]=useState(false);
  const [feedback,setFeedback]=useState("");
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const fields=new FormData(event.currentTarget);
    setBusy(true);setFailure(null);setFeedback("");
    try{
      if(board){
        const result=await api<Schema<"ProgrammeIngestionResult">>(`source-admin/programme-sources/${encodeURIComponent(board.key)}/intake`,json("POST",JSON.parse(String(fields.get("batch")))));
        setFeedback(`Programme records stored: ${result.stored}.`);
      }else{
        await api<Schema<"ProgrammeSourceKey">>("source-admin/programme-sources",json("POST",Object.fromEntries(fields)));
        setFeedback("Organizer source recorded. Record written permission before importing.");
      }
      await client.invalidateQueries({predicate:query=>String(query.queryKey[1]).startsWith("source-admin/")||String(query.queryKey[1]).startsWith("programmes?")});
    }catch(error){setFailure(error);}
    finally{setBusy(false);}
  }
  return <form className="stack-section" onSubmit={submit}>
    {board?<label className="field">Reviewed JSON programme batch<textarea required name="batch" rows={6} maxLength={524288} placeholder={'{"records": [...]}'}/></label>:<div className="form-grid">
      <label className="field">Organizer key<input name="key" required maxLength={64}/></label>
      <label className="field">Organizer name<input name="organizer" required maxLength={150}/></label>
      <label className="field">Official URL<input name="official_url" type="url" required/></label>
      <label className="field">Reviewed identity reference<input name="identity_reference" required maxLength={500}/></label>
    </div>}
    <button type="submit" className="button primary" disabled={busy}>{board?"Import programme batch":"Record organizer source"}</button>
    {failure?<Failure error={failure}/>:null}{feedback&&<p role="status">{feedback}</p>}
  </form>;
}

function PermissionForm({board}:{board:Board}){
  const client=useQueryClient();
  const [decision,setDecision]=useState<Decision>("disabled");
  const [feedback,setFeedback]=useState("");
  const [busy,setBusy]=useState(false);
  const [failure,setFailure]=useState<unknown>(null);
  const approval=decision==="authorized";
  const optionalFields=board.provider==="official-programme"?["eligibility","programme_schedule","programme_details","application_stages","compensation"]:["description","compensation","eligibility","published_at"];
  async function submit(event:FormEvent<HTMLFormElement>){
    event.preventDefault();
    const data=new FormData(event.currentTarget);
    const expiry=String(data.get("expiry")??"");
    setFeedback("");setFailure(null);setBusy(true);
    try{
      await api(`source-admin/boards/${encodeURIComponent(board.key)}/permission`,json("PUT",{
        status:decision,reference:data.get("reference"),expires_at:expiry?new Date(expiry).toISOString():null,
        catalogue_display:data.has("display"),commercial_display:data.has("commercial"),local_index:data.has("index"),
        fields:data.getAll("fields"),refresh_minutes:Number(data.get("refresh")??360),
        retention_days:Number(data.get("retention")??7),takedown_reference:data.get("takedown"),
      }));
      await client.invalidateQueries({predicate:query=>String(query.queryKey[1]).startsWith("source-admin/")});
      setFeedback("Decision recorded.");
    }catch(error){setFailure(error);}
    finally{setBusy(false);}
  }
  return <form onSubmit={submit} className="stack-section">
    <div className="form-grid">
      <label className="field">Decision<select value={decision} onChange={event=>setDecision(event.target.value as Decision)}>
        <option value="permission_pending">Reopen verification without authorizing ingestion</option><option value="disabled">Disable</option><option value="restricted">Restrict</option><option value="revoked">Revoke</option>
        <option value="authorized" disabled={!board.verified_at}>Authorize</option>
      </select></label>
      <label className="field">Written decision reference<input name="reference" required maxLength={600}/></label>
      {approval&&<>
        <label className="field">Expiry (local time)<input name="expiry" type="datetime-local" required/></label>
        <label className="field">Takedown contact or reference<input name="takedown" required maxLength={300}/></label>
        <label className="field">Minimum minutes between refreshes<input name="refresh" type="number" min={15} max={43200} defaultValue={360} required/></label>
        <label className="field">Retention in days<input name="retention" type="number" min={1} max={365} defaultValue={7} required/></label>
      </>}
    </div>
    {approval&&<fieldset className="stack-section"><legend>Scope covered by the written permission</legend>
      <label><input type="checkbox" name="display" required/> Display employer, title, locations and original links in the catalogue</label><br/>
      <label><input type="checkbox" name="commercial"/> Commercial display</label><br/>
      {board.provider!=="official-programme"&&<label><input type="checkbox" name="index"/> Local processing and indexing of permitted descriptions</label>}
      <div className="button-row">{optionalFields.map(field=><label key={field}><input name="fields" value={field} type="checkbox"/> {words(field)}</label>)}</div>
    </fieldset>}
    <p>Changing a decision clears the board’s cached listing data. Authorized boards can repopulate on the next permitted refresh.</p>
    <button type="submit" className="button primary" disabled={busy}>Save source decision</button>
    {failure?<Failure error={failure}/>:null}{feedback&&<p role="status">{feedback}</p>}
  </form>;
}

export function SourceAdmin(){
  const [offset,setOffset]=useState(0);
  const sources=useAPI<Board[]>(`source-admin/boards?limit=20&offset=${offset}`);
  const coverage=useAPI<Coverage>("source-admin/coverage",sources.isSuccess);
  return <>
    <PageHeading title="Source administration" description="Review employer ownership, source rights and catalogue coverage."/>
    <State query={sources}>
      {coverage.data&&<section className="stack-section"><h2>Coverage</h2><p>{coverage.data.scope}</p>
        <ul>{[
          ["Candidate boards",coverage.data.candidate_boards],["Verified boards",coverage.data.verified_boards],
          ["Authorized boards",coverage.data.authorized_boards],["Ingested boards",coverage.data.active_ingestion_boards],
          ["Unique listings",coverage.data.unique_listings],["India-based",coverage.data.india_based],
          ["Indian internships",coverage.data.india_internships],["Fresher opportunities",coverage.data.india_freshers],
          ["Remote India",coverage.data.remote_india],
          ["Authorised programme sources",coverage.data.authorized_programme_sources],
          ["Active programmes in India",coverage.data.india_programmes],
        ].map(([label,value])=><li key={label}>{label} · {value}</li>)}</ul>
        <details><summary>Coverage breakdown and recent source errors</summary>
          <ul>{Object.entries(coverage.data.by_city).map(([label,value])=><li key={label}>{words(label)} · {value}</li>)}</ul>
          <ul>{Object.entries(coverage.data.by_category).map(([label,value])=><li key={label}>{words(label)} · {value}</li>)}</ul>
          <ul>{coverage.data.recent_source_errors.map((error,index)=><li key={index}>Run {error.run_id} · {error.kind} · {error.message}</li>)}</ul>
        </details>
      </section>}
      {coverage.error&&<Failure error={coverage.error} retry={coverage.refetch}/>}
      <details className="workspace-panel stack-section"><summary>Record an official programme organizer</summary><ProgrammeSourceForm/></details>
      {!sources.data?.length&&<Empty title="No candidates on this page" body="Import a reviewed employer seed directory using the source discovery CLI."/>}
      {sources.data?.map(board=><article key={board.key} className="notice stack-section">
        <h2>{board.company}</h2>
        <p>{board.provider} · {board.slug} · {board.domain}</p>
        <p>Permission {words(board.permission?.status??"pending")} · Health {words(board.health)} · {board.allowed?"Eligible for catalogue use":"Excluded from catalogue"}</p>
        <p>Discovered {date(board.discovered_at)} · Verified {date(board.verified_at)}</p>
        <p>Last successful ingestion {date(board.last_successful_ingestion)} · Last failed or partial ingestion {date(board.last_failed_or_partial_ingestion)}</p>
        {externalUrl(board.career_url)&&<a href={board.career_url} className="text-link" target="_blank" rel="noreferrer">Official career page</a>}
        <details><summary>Evidence and ingestion history</summary>
          <dl>{Object.entries(board.evidence).map(([label,value])=><div key={label}><dt>{words(label)}</dt><dd>{typeof value==="string"?value:JSON.stringify(value)}</dd></div>)}</dl>
          {board.permission&&<p>Decision reference {board.permission.reference} · Expires {date(board.permission.expires_at)}</p>}
          <ul>{board.ingestion.map(run=><li key={run.id}>{date(run.started_at)} · {run.status} · {run.seen} of {run.raw_count} listings observed</li>)}</ul>
        </details>
        <details><summary>Record permission or takedown</summary><PermissionForm board={board}/></details>
        {board.provider==="official-programme"&&board.allowed&&<details><summary>Import approved programme announcements</summary><ProgrammeSourceForm board={board}/></details>}
      </article>)}
      <div className="button-row">
        <button className="button secondary" type="button" disabled={!offset} onClick={()=>setOffset(offset-20)}>Previous</button>
        <button className="button secondary" type="button" disabled={(sources.data?.length??0)<20} onClick={()=>setOffset(offset+20)}>Next</button>
      </div>
    </State>
  </>;
}
