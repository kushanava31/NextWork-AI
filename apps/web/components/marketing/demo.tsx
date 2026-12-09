"use client";

import { ArrowDownRight, ArrowUpRight, Bookmark, BriefcaseBusiness, Check, ChevronDown, CircleHelp, Compass, FileText, GraduationCap, LayoutGrid, ListFilter, MapPin, PanelsTopLeft, Search, ShieldCheck, Target, Terminal } from "lucide-react";
import { useState } from "react";
import { LineTab, LineTabList, LineTabPanel, LineTabs } from "@/components/registry/line-tabs";

const roles = [
  { title:"Software Engineering Intern", employer:"Example Software Co.", city:"Bengaluru", source:"Greenhouse", letter:"S", focus:"Python", proof:"API project" },
  { title:"Data Analyst Intern", employer:"Example Data Studio", city:"Pune", source:"Lever", letter:"D", focus:"SQL", proof:"Sales analysis" },
  { title:"Junior Product Engineer", employer:"Example Product Lab", city:"Remote, India", source:"Ashby", letter:"P", focus:"React", proof:"Project portfolio" },
];

export function DemoBoard({interactive = false}: {interactive?:boolean}) {
  const [selected, setSelected] = useState(0);
  const current = roles[selected];
  return <div className="demo-window">
    <div className="demo-bar"><div className="window-dots"><i/><i/><i/></div><span><PanelsTopLeft size={13}/> NextWork workspace</span><span className="demo-label">Illustrative preview</span></div>
    <div className="demo-body">
      <aside className="demo-rail"><b className="demo-identity"><span>N</span> Overview</b>
        <div><LayoutGrid size={14}/> Dashboard</div><div className="demo-current"><Compass size={14}/> Discover</div><div><Bookmark size={14}/> Saved</div><div><BriefcaseBusiness size={14}/> Applications</div>
        <div className="demo-rail-gap"><GraduationCap size={14}/> Career</div><div><Terminal size={14}/> Assistant</div>
      </aside>
      <div className="demo-main">
        <div className="demo-content">
          <div className="demo-breadcrumb">Opportunities <ChevronDown size={11}/> Discover</div>
          <h2>Discover opportunities</h2>
          <div className="demo-search"><Search size={13}/> Search opportunities <ListFilter size={13}/></div>
          <div className="demo-filters"><span>India</span><span>Early career</span></div>
          <div className="demo-results">
            {roles.map((role,index) => {
              const inner = <><span className="employer-symbol">{role.letter}</span><span><strong>{role.title}</strong><small>{role.employer} · {role.city}</small></span><ArrowUpRight className="demo-row-arrow" size={13}/></>;
              return interactive ? <button type="button" aria-pressed={selected===index} onClick={() => setSelected(index)} className="demo-row" key={role.title}>{inner}</button> : <div className="demo-row" key={role.title}>{inner}</div>;
            })}
          </div>
        </div>
        <div className="demo-inspector">
          <div className="demo-eyebrow">Opportunity details</div>
          <div className="employer-symbol inspector-logo">{current.letter}</div>
          <h3>{current.title}</h3>
          <div className="demo-source"><MapPin size={12}/> {current.city}</div>
          <div className="demo-source"><FileText size={12}/> {current.source}</div>
          <hr/>
          <b><Target size={13}/> Evidence of fit</b>
          <p><Check size={12}/> {current.focus} · {current.proof}</p>
          <p><CircleHelp size={12}/> Eligibility to review</p>
          <b><ShieldCheck size={13}/> Listing quality</b>
          <p>Look for source and pay details.</p>
        </div>
      </div>
    </div>
  </div>;
}

const topics = [
  {id:"discover", title:"Discover", heading:"Start with the listing, and its source.", description:"Browse a stored catalogue of opportunities in India, including remote listings with explicit India eligibility. Check the original posting before you apply.", icon:Compass, rows:["Filter by location and career stage","View source and observation date","Check listing information"]},
  {id:"match", title:"Match", heading:"See the reasons behind a match.", description:"Compare a role with reviewed evidence from your own work. Recommendations show relevant skills, gaps and eligibility details to check.", icon:Target, rows:["Relevant skill: Python","Supporting evidence: API project","Review: graduation cohort"]},
  {id:"track", title:"Track", heading:"Keep the application record clear.", description:"Review a draft, continue on the employer’s site, and record when you submitted it. Applicant reports and confirmed receipts have distinct states.", icon:BriefcaseBusiness, rows:["Opportunity and original source","Review current draft","Applicant-reported submission"]},
  {id:"learn", title:"Find skill gaps", heading:"Build a project with a purpose.", description:"Use a role sample to identify gaps. See projects and milestones that could help you demonstrate the evidence employers ask for.", icon:GraduationCap, rows:["Target role: Backend engineering","Evidence gap: database migrations","Project milestone: apply and roll back a schema change"]},
  {id:"assistant", title:"Ask the assistant", heading:"Follow the work as it happens.", description:"Start an approved career research turn and see the tools it uses and the evidence behind its final answer.", icon:Terminal, rows:["Read opportunity catalogue","Compare reviewed evidence","Return source references"]},
];

export function Showcase() {
  return <LineTabs defaultValue="discover" className="showcase-tabs">
    <LineTabList className="showcase-tab-list" aria-label="Explore features">{topics.map(({id,title,icon:Icon}) => <LineTab key={id} value={id}><Icon size={16}/>{title}</LineTab>)}</LineTabList>
    {topics.map((tab) => <LineTabPanel value={tab.id} className="showcase-panel" key={tab.id}>
      <div className="showcase-copy"><h3>{tab.heading}</h3><p>{tab.description}</p><ul>{tab.rows.map(row => <li key={row}><ArrowDownRight size={15}/>{row}</li>)}</ul></div>
      {tab.id === "discover" ? <DemoBoard interactive/> : <div className="demo-window showcase-preview">
        <div className="demo-bar"><span><tab.icon size={15}/> {tab.title}</span><span className="demo-label">Illustrative preview</span></div>
        <div className="example-detail">{tab.rows.map((row,index) => <div key={row} className="example-row"><span className="example-icon">{index === 2 ? <ArrowDownRight size={17}/> : <tab.icon size={17}/>}</span><strong>{row}</strong></div>)}</div>
      </div>}
    </LineTabPanel>)}
  </LineTabs>;
}
