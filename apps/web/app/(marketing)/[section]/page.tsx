import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowUpRight } from "lucide-react";
import { FAQ } from "@/components/marketing/faq";
import { features, steps } from "@/components/marketing/content";

const pages = {
  features: ["Features","Follow an opportunity from discovery to a reviewed application."],
  "how-it-works": ["How it works","Build a profile, explore opportunities and decide what to do next with the evidence in front of you."],
  opportunities: ["Opportunities in India","Explore early-career listings with source attribution and eligibility information where available."],
  "for-students": ["Built for students in India","Find internships and early-career roles, check the requirements, and build evidence from the work you already do."],
  pricing: ["Private beta","NextWork currently uses operator-issued access. Public plans and billing are unavailable."],
  about: ["About NextWork","A personal career intelligence workspace for students and early-career professionals in India."],
  contact: ["Contact","For beta access, contact the operator who provisioned your account. For product guidance, use the help centre."],
  help: ["Help centre","Find guidance on access, résumé uploads, evidence and the opportunity catalogue."],
  changelog: ["Changelog","Track what has changed in NextWork."],
  privacy: ["Privacy","Your profile, documents, applications and agent runs are scoped to your account."],
  terms: ["Terms of use","NextWork is an early-access career research and organisation tool."],
  signup: ["Get started","NextWork is currently in private beta. Your operator creates your profile and gives you an access token."],
} as const;
type Section=keyof typeof pages;
const copy:Partial<Record<Section, [string,string][]>> = {
  opportunities:[["Supported sources","The signed-in catalogue draws on configured Greenhouse, Lever and Ashby boards. Every result retains its source link."],["Coverage","Available fields depend on what the employer disclosed. Hackathon and research opportunity feeds are not connected."]],
  "for-students":[["Location and entry level","Use city, internship or fresher filters. Remote roles are identified as India-eligible only when available source evidence supports it."],["Skills and pay","Review academic and experience requirements on each listing. Pay is shown in its disclosed currency and period, including INR where provided."]],
  pricing:[["Beta access","An operator issues a time-limited access token. Existing beta participants can sign in with their token."]],
  about:[["Why it exists","Job searches leave people switching between listings, résumés and spreadsheets. NextWork brings together original postings, reviewed evidence and application records."],["How it evaluates","Trust reports describe observed signals and missing details. Recommendations explain fit against your profile. Neither predicts a hiring outcome."]],
  contact:[["Support and provisioning","Access and integrations are managed by your NextWork operator. There is no public support inbox connected to this beta."]],
  help:[["Documentation","Sign in with the token your operator provides. Onboarding guides you through your profile, original résumé PDF, career goals and preferences."],["Working with opportunities","Use the catalogue filters to find roles, open details to review the original source and use Prepare application to create a reviewable draft."]],
  changelog:[["Phase 12 · Website and workspace","Public product pages and a browser workspace connected to the career API."],["Phase 11 · REST API","Authenticated profile, catalogue, application and agent endpoints with live execution events."],["Phase 9 · Assisted applications","Application previews, exact-payload approval rules and manual employer handoff."]],
  privacy:[["Profile and documents","Profile data, uploaded documents and evidence are available to the owning account. The browser keeps appearance preferences and device-local saves separately."],["Security","The web session uses an HTTP-only cookie. The FastAPI server checks the owner for private records. Google credentials stay server-side."],["Consent and permissions","Hosted reasoning requires separate consent where available. You can manage integrations and revoke access in the workspace."],["Private beta research","Optional activity events contain your account reference, action name and timestamp. They do not contain search text, résumés or prompts. In Settings → Privacy, disable activity collection and delete past events, report a problem, export data or delete your account."]],
  terms:[["Use the original source","Verify eligibility, deadlines and employer statements with the original posting. A trust warning calls for review, and a relevance score describes fit."],["Applications and access","You decide what to submit. Real applications go through the employer site. Keep issued access credentials private and use only accounts you are authorised to connect."]],
  signup:[["Already have an access token?","Sign in to start onboarding. If you need an account or a new token, ask your beta operator."]],
};
const sections=Object.keys(pages) as Section[];
function isSection(value:string):value is Section {return Object.hasOwn(pages,value);}
export function generateStaticParams(){return sections.map(section=>({section}));}
export async function generateMetadata({params}:{params:Promise<{section:string}>}):Promise<Metadata> {
  const {section}=await params;if(!isSection(section))return {};
  return {title:pages[section][0],description:pages[section][1],alternates:process.env.NEXTMOVE_SITE_URL?{canonical:`/${section}`}:undefined,robots:section==="signup"?{index:false}:undefined,openGraph:{title:pages[section][0],description:pages[section][1],type:"website"}};
}
export default async function PublicPage({params}:{params:Promise<{section:string}>}) {
  const {section}=await params;
  if(!isSection(section))notFound();
  const [title,description]=pages[section];
  return <div className="container-wide editorial-page">
    <header className="editorial-heading"><Link className="text-link" href="/">NextWork AI <ArrowUpRight size={14}/></Link><h1>{title}</h1><p>{description}</p></header>
    {section==="features"&&<div className="editorial-rows">{features.map(f=><article id={f.id} key={f.id}><h2>{f.title}</h2><p>{f.description}</p><Link className="text-link" href={f.route}>Open workspace <ArrowUpRight size={15}/></Link></article>)}</div>}
    {section==="how-it-works"&&<ol className="editorial-rows">{steps.map(([t,d],i)=><li key={t}><span className="eyebrow">Step {i+1}</span><h2>{t}</h2><p>{d}</p></li>)}</ol>}
    {!!copy[section]&&<div className="editorial-rows">{copy[section]?.map(([t,d])=><article key={t} id={t.toLowerCase().replaceAll(" ","-")}><h2>{t}</h2><p>{d}</p></article>)}</div>}
    {section==="help"&&<section id="faq"><h2>Frequently asked questions</h2><FAQ/></section>}
    <div className="button-row"><Link className="button primary" href={section==="opportunities"?"/app/discover":"/login"}>{section==="opportunities"?"Open discovery":"Sign in"}<ArrowUpRight size={16}/></Link>
    {section!=="help"&&<Link href="/help" className="button secondary">Help centre</Link>}</div>
  </div>;
}
