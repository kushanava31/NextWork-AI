"use client";
import Link from "next/link";
import { Documents,PreferencesForm,ProfileForm,ProjectForm } from "./forms";
import { Integrations } from "./settings";
import { usePreference } from "./persistent";
import { State,useAPI } from "./state";
import { type Schema } from "@/lib/api";
import { useBetaEvent, useBetaView } from "./beta-events";
import { onboardingSteps } from "@/lib/onboarding";
export function Onboarding({step}:{step?:string}){
  const record=useBetaEvent();
  useBetaView("onboarding_started");
  const [last,setLast]=usePreference("onboarding","profile");
  const selected=step??(onboardingSteps.find(([key])=>key===last)?.[0]??"profile");
  const index=onboardingSteps.findIndex(([key])=>key===selected);
  const next=onboardingSteps[index+1]?.[0];
  const previous=onboardingSteps[index-1]?.[0];
  const profile=useAPI<Schema<"ProfileView">>("profile");
  return <div className="container-wide onboarding">
    <nav className="subnav" aria-label="Onboarding steps">{onboardingSteps.map(([key,title])=><Link aria-current={selected===key?"page":undefined} key={key} onClick={()=>setLast(key)} href={`/onboarding/${key}`}>{title}</Link>)}</nav>
    <header className="editorial-heading"><div className="eyebrow">Step {index+1} of {onboardingSteps.length}</div><h1>{onboardingSteps[index]?.[1]}</h1><p>Your profile helps NextWork explain which roles fit and what information is missing. You can return to edit these details later.</p></header>
    <section className="workspace-panel">
      {selected==="profile"&&<State query={profile}>{profile.data&&<ProfileForm inform={profile.data.information}/>}</State>}
      {selected==="resume"&&<><p>A résumé is optional. You can use your target role and preferences to start searching.</p><Documents/></>}
      {(selected==="career-goals"||selected==="preferences")&&<State query={profile}>{profile.data&&<PreferencesForm preferences={profile.data.preferences} goalsOnly={selected==="career-goals"}/>}</State>}
      {selected==="projects"&&<><p>Coursework and personal projects count. You can add one when you have something to share.</p><ProjectForm/></>}
      {selected==="integrations"&&<Integrations embedded/>}
      {selected==="review"&&<State query={profile}><p><strong>Profile:</strong> {profile.data?.information.name||"Name not entered"}</p><p><strong>Target roles:</strong> {profile.data?.preferences.target_roles.join(", ")||"No roles selected"}</p><p><strong>Projects:</strong> {profile.data?.projects.length??0}</p><p className="inset-note">You can return to Career profile to review facts and update your information.</p></State>}
    </section>
    <div className="button-row">
      {selected==="profile"&&<Link className="text-link" href="/onboarding/career-goals" onClick={()=>setLast("career-goals")}>Choose a target role first</Link>}
      {previous&&<Link className="button secondary" href={`/onboarding/${previous}`}>Back</Link>}
      <Link className="button primary" onClick={()=>{setLast(next??"done");if(!next)record("onboarding_completed");}} href={next?`/onboarding/${next}`:"/app/dashboard"}>{next?"Continue":"Enter workspace"}</Link>
      {(selected==="career-goals"||selected==="review")&&<Link className="button secondary" href="/app/discover" onClick={()=>{setLast("done");record("onboarding_completed");}}>Explore opportunities now</Link>}
      {next&&["resume","projects","integrations"].includes(selected)&&<Link className="text-link" onClick={()=>setLast(next)} href={`/onboarding/${next}`}>Skip this step</Link>}
    </div>
  </div>;
}
