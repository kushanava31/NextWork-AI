import type { Metadata } from "next";
import { notFound,redirect } from "next/navigation";
import { Dashboard } from "@/components/workspace/dashboard";
import { Discovery,OpportunityDetail,Saved } from "@/components/workspace/discovery";
import { CareerProfile,Gaps,Learning,Market,Projects,Skills } from "@/components/workspace/career";
import { ApplicationDetail,Applications } from "@/components/workspace/applications";
import { AgentConversation,AgentHome } from "@/components/workspace/agent";
import { Integrations,Notifications,Settings } from "@/components/workspace/settings";
import { BetaAdmin } from "@/components/workspace/beta-research";
import { SourceAdmin } from "@/components/workspace/sources";
import { Programmes } from "@/components/workspace/programmes";
import { CareerCalendar,InterviewWorkspace,PrintResume,ResumeWorkspace } from "@/components/workspace/product-tools";
import { words } from "@/lib/api";

const categories=["internships","jobs","fresher-jobs","entry-level"];
const programmes={hackathons:"hackathon",research:"research-internship",competitions:"technical-competition",fellowships:"fellowship","open-source":"open-source",apprenticeships:"apprenticeship"} as const;
const settings=["account","preferences","privacy","permissions"];
const uuid=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
type Params={params:Promise<{route?:string[]}>};
export async function generateMetadata({params}:Params):Promise<Metadata>{
  const [group,sub]=((await params).route??[]);
  const title=sub&&!uuid.test(sub)?words(sub):group?words(group):"Dashboard";
  return {title:title.charAt(0).toUpperCase()+title.slice(1)};
}
export default async function Workspace({params}:Params){
  const route=(await params).route??[];
  const [group,sub]=route;
  if(route.length>2)notFound();
  if(!group)redirect("/app/dashboard");
  if(group==="dashboard"&&!sub)return <Dashboard/>;
  if(group==="discover"){
    if(sub==="programmes")return <Programmes/>;
    if(sub&&Object.hasOwn(programmes,sub))return <Programmes fixed={programmes[sub as keyof typeof programmes]}/>;
    if(!sub||categories.includes(sub))return <Discovery category={sub??"all"}/>;
    if(uuid.test(sub))return <OpportunityDetail id={sub}/>;
  }
  if(group==="beta-admin"&&!sub)return <BetaAdmin/>;
  if(group==="source-admin"&&!sub)return <SourceAdmin/>;
  if(group==="saved"&&!sub)return <Saved/>;
  if(group==="applications"){
    if(!sub)return <Applications/>;
    if(uuid.test(sub))return <ApplicationDetail id={sub}/>;
  }
  if(group==="career"){
    if(!sub)redirect("/app/career/profile");
    if(sub==="profile")return <CareerProfile/>;
    if(sub==="skills")return <Skills/>;
    if(sub==="projects")return <Projects/>;
    if(sub==="skill-gaps")return <Gaps/>;
    if(sub==="market-intelligence")return <Market/>;
  }
  if(group==="learning"&&!sub)return <Learning/>;
  if(group==="interviews"&&!sub)return <InterviewWorkspace/>;
  if(group==="calendar"&&!sub)return <CareerCalendar/>;
  if(group==="resumes"){if(!sub)return <ResumeWorkspace/>;if(uuid.test(sub))return <PrintResume id={sub}/>;}
  if(group==="agent"){
    if(!sub)return <AgentHome/>;
    if(uuid.test(sub))return <AgentConversation key={sub} id={sub}/>;
  }
  if(group==="integrations"&&!sub)return <Integrations/>;
  if(group==="notifications"&&!sub)return <Notifications/>;
  if(group==="settings"){if(!sub)redirect("/app/settings/account");if(settings.includes(sub))return <Settings section={sub}/>;}
  notFound();
}
