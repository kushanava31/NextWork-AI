"use client";

import { useSearchParams,useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import { ArrowUpRight } from "lucide-react";
import { type Schema,date,externalUrl,words } from "@/lib/api";
import { Documents,ProfileForm,ProjectForm,SkillEvidence } from "./forms";
import { PageHeading } from "./shell";
import { Empty,State,useAPI,useDevice } from "./state";

const DemandChart=dynamic(()=>import("./demand-chart"),{ssr:false,loading:()=> <p role="status">Loading chart…</p>});

export function CareerProfile(){
  const profile=useAPI<Schema<"ProfileView">>("profile");
  return <><PageHeading title="Career profile" description="Manage your professional details, academic information and résumé."/><section className="workspace-panel"><h2>Personal and academic information</h2><State query={profile}>{profile.data&&<ProfileForm inform={profile.data.information}/>}</State></section><section className="workspace-panel stack-section"><h2>Documents and fact review</h2><Documents/></section></>;
}
export function Skills(){
  const profile=useAPI<Schema<"ProfileView">>("profile");
  return <><PageHeading title="Skills" description="Review the source and strength of your skill evidence."/><State query={profile}>{profile.data?.skills.length?profile.data.skills.map(skill=><details className="workspace-panel stack-section" key={skill.key}><summary><strong>{skill.name}</strong> · {skill.evidence.length} evidence items</summary>{skill.evidence.map(item=><SkillEvidence key={item.id} item={item}/>)}</details>):<Empty title="No skill evidence yet" body="Upload a résumé or add a project to begin collecting evidence." href="/app/career/profile" label="Open career profile"/>}</State></>;
}
export function Projects(){
  const profile=useAPI<Schema<"ProfileView">>("profile");
  return <><PageHeading title="Projects" description="Keep a record of what you built and how you contributed."/><div className="detail-grid"><section className="workspace-panel"><h2>Project evidence</h2><State query={profile}>{profile.data?.projects.length?profile.data.projects.map(project=><article className="evidence-finding" key={project.id}><h3>{project.title}</h3><p className="preline">{project.description}</p>{externalUrl(project.repository_url)&&<a className="text-link" href={externalUrl(project.repository_url)!} target="_blank" rel="noreferrer">Repository <ArrowUpRight size={14}/></a>}</article>):<Empty title="No projects yet" body="Add a project or import an authorised GitHub repository through the operator CLI."/>}</State></section><section className="workspace-panel"><h2>Add project</h2><ProjectForm/><p className="inset-note">GitHub evidence is imported through the existing operator workflow. Imported projects appear here.</p></section></div></>;
}
function RoleForm({role,path,label}:{role:string;path:string;label:string}){
  const router=useRouter();
  return <form className="filter-bar" key={role} onSubmit={event=>{event.preventDefault();const value=String(new FormData(event.currentTarget).get("role")??"").trim();if(value)router.push(`${path}?role=${encodeURIComponent(value)}`);}}><label className="field grow">Target role<input name="role" defaultValue={role} maxLength={120} required placeholder="Backend engineer"/></label><button className="button primary">{label}</button></form>;
}
function ReportContext({report}:{report:Schema<"MarketReport">}){
  return <section className="workspace-panel"><h2>Observed sample</h2><p><strong>{report.sample_size}</strong> listings · {date(report.observed_from)} to {date(report.observed_to)}</p><p>{report.cohort_rule}</p>{report.coverage.map(row=><p key={`${row.provider}/${row.board}`}>{row.provider} · {row.board} · {row.postings} postings</p>)}{report.limitations.map((item,i)=><p className="inset-note" key={i}>{item}</p>)}</section>;
}
function Suggestions({projects,progress=false}:{projects:Schema<"ProjectRecommendation">[];progress?:boolean}){
  const [done,setDone]=useDevice<string[]>("milestones",[]);
  if(!projects.length)return <Empty title="No projects suggested" body="Try another role or add profile evidence. Recommendations depend on the current sample."/>;
  return <>{projects.map(project=><article className="workspace-panel stack-section" key={project.title}><h2>{project.title}</h2><p>{project.why}</p><p>Develops {project.develops.join(", ")}.</p><ol className="milestones">{project.milestones.map((milestone,i)=>{
    const key=`${project.title}/${milestone.step}`,checked=done.includes(key);
    return <li key={key}>{progress?<label className="check-label"><input type="checkbox" checked={checked} onChange={()=>setDone(checked?done.filter(x=>x!==key):[...done,key])}/><strong>{milestone.step}</strong></label>:<strong>{i+1}. {milestone.step}</strong>}<p>{milestone.demonstration}</p></li>;
  })}</ol><p><strong>Completion evidence:</strong> {project.completion_evidence}</p>{project.motivated_by.map((item,i)=>externalUrl(item.source_url)&&<p key={i}><a className="text-link" href={externalUrl(item.source_url)!} target="_blank" rel="noreferrer">{item.title} <ArrowUpRight size={14}/></a></p>)}</article>)}</>;
}
export function Market(){
  const params=useSearchParams();
  const profile=useAPI<Schema<"ProfileView">>("profile");
  const role=params.get("role")??profile.data?.preferences.target_roles[0]??"";
  const report=useAPI<Schema<"MarketReport">>(`career/market?role=${encodeURIComponent(role)}`,Boolean(role));
  return <><PageHeading title="Market intelligence" description="Review observed skill demand and source coverage for a role."/><RoleForm role={role} path="/app/career/market-intelligence" label="View market"/>
    {role?<State query={report}>{report.data&&<><ReportContext report={report.data}/><section className="workspace-panel stack-section"><h2>Required skills</h2>{report.data.required_skills.length?<><DemandChart data={report.data.required_skills.slice(0,8)}/><table className="data-table"><caption className="sr-only">Required skill demand</caption><thead><tr><th>Skill</th><th>Postings</th></tr></thead><tbody>{report.data.required_skills.map(s=><tr key={s.skill}><td>{s.skill}</td><td>{s.postings}</td></tr>)}</tbody></table></>:<p>The sample contains no required skill mentions.</p>}</section>
      <section className="workspace-panel stack-section"><h2>Technology combinations</h2>{report.data.technology_combinations.length?report.data.technology_combinations.map((item,i)=><div className="record-row" key={i}><span>{item.skills.join(" + ")}</span><span>{item.postings} postings</span></div>):<p>No combinations are reported for this sample.</p>}</section></>}</State>:<Empty title="Choose a role to explore" body="Enter a target role to look up the observed market sample."/>}</>;
}
export function Gaps(){
  const params=useSearchParams();
  const profile=useAPI<Schema<"ProfileView">>("profile");
  const role=params.get("role")??profile.data?.preferences.target_roles[0]??"";
  const report=useAPI<Schema<"GrowthReport">>(`career/gaps?role=${encodeURIComponent(role)}`,Boolean(role));
  return <><PageHeading title="Skill gaps" description="Compare role demand with the evidence in your profile."/><RoleForm role={role} path="/app/career/skill-gaps" label="Analyse skill gaps"/>
    {role?<State query={report}>{report.data&&<><ReportContext report={report.data.market}/><section className="workspace-panel stack-section"><h2>Capability and evidence</h2>{report.data.gaps.length?report.data.gaps.map(gap=><div className="record-row" key={gap.skill}><span><strong>{gap.skill}</strong><small>Required in {gap.required_postings} · Preferred in {gap.preferred_postings}</small></span><span className="tag">{words(gap.state)}</span></div>):<p>No skill gaps are available for this sample.</p>}</section><Suggestions projects={report.data.projects}/></>}</State>:<Empty title="Choose a role to compare" body="Enter a target role to compare the market sample with your profile."/>}</>;
}
export function Learning(){
  const params=useSearchParams();const role=params.get("role")??"";
  const plan=useAPI<Schema<"LearningPlan">>(`learning-plan${role?`?role=${encodeURIComponent(role)}`:""}`);
  return <><PageHeading title="Learning roadmap" description="Choose a project and track its milestones on this device."/><RoleForm role={role||plan.data?.report?.market.role||""} path="/app/learning" label="View roadmap"/>
    <State query={plan}>{plan.data?.report?<><ReportContext report={plan.data.report.market}/><Suggestions projects={plan.data.report.projects} progress/></>:<Empty title="A target role is needed" body={plan.data?.message??"Enter a role or save a target in your preferences."} href="/app/settings/preferences" label="Edit preferences"/>}</State></>;
}
