import Link from "next/link";
import { ArrowRight, ArrowUpRight, BookOpen, BriefcaseBusiness, Check, Compass, FileText, MapPin, ShieldCheck, Target } from "lucide-react";
import { Showcase } from "@/components/marketing/demo";
import { FAQ } from "@/components/marketing/faq";
import { features, steps } from "@/components/marketing/content";
import { CareerCrowdHero } from "@/components/ui/career-crowd-hero";
import { Reveal } from "@/components/registry/reveal";

const icons = [Compass, Target, ShieldCheck, BookOpen, FileText, BriefcaseBusiness];

export default function Home() {
  return <>
    <CareerCrowdHero/>
    <div className="source-strip home-sources"><div className="container-wide"><span>Opportunity sources</span><div><b>Greenhouse</b><b>Lever</b><b>Ashby</b></div><Link href="/opportunities">Where listings come from <ArrowUpRight size={15}/></Link></div></div>
    <section className="section container-wide" id="product">
      <div className="section-intro"><span className="eyebrow">The workspace</span><h2>See the work behind your next move.</h2><p>Search, review your fit, and keep track of the opportunities worth pursuing.</p></div>
      <Reveal><Showcase/></Reveal>
    </section>
    <section className="section section-muted"><div className="container-wide editorial-grid">
      <div className="section-intro"><span className="eyebrow">A clearer search</span><h2>Know what to check before you apply.</h2><p>Listings can leave important questions unanswered. NextWork puts the available evidence where you need it.</p></div>
      <dl className="paired-list">
        <div><dt>Listings are scattered</dt><dd>Search supported employer boards in one catalogue, with the original links intact.</dd></div>
        <div><dt>Fit is hard to judge</dt><dd>See matching skills, unresolved requirements and supporting project evidence.</dd></div>
        <div><dt>Applications are repetitive</dt><dd>Prepare a draft from your profile, then review it and apply on the employer’s site.</dd></div>
      </dl>
    </div></section>
    <section className="section container-wide"><div className="section-intro"><span className="eyebrow">What you can do</span><h2>From the first search to the follow-up.</h2></div>
      <div className="feature-grid">{features.map((feature,i) => {const Icon=icons[i];return <article key={feature.id}><Icon size={21}/><h3>{feature.title}</h3><p>{feature.description}</p></article>;})}</div>
      <Link href="/features" className="text-link">Explore all features <ArrowUpRight size={16}/></Link>
    </section>
    <section className="section section-muted"><div className="container-wide">
      <div className="section-intro"><span className="eyebrow">How it works</span><h2>One useful step at a time.</h2></div>
      <ol className="step-grid">{steps.map(([title,text],i) => <li key={title}><span aria-hidden="true">{String(i+1).padStart(2,"0")}</span><h3>{title}</h3><p>{text}</p></li>)}</ol>
      <Link href="/how-it-works" className="text-link">See the full walkthrough <ArrowUpRight size={16}/></Link>
    </div></section>
    <section className="section container-wide editorial-grid">
      <div className="section-intro"><span className="eyebrow"><MapPin size={15}/> India-first search</span><h2>Find roles you can actually apply for.</h2><p>Explore opportunities in Bengaluru, Hyderabad, Pune, Mumbai, Delhi NCR, Chennai and beyond. Remote-in-India listings show that scope when the source supports it.</p><Link href="/for-students" className="text-link">For students and fresh graduates <ArrowUpRight size={16}/></Link></div>
      <div className="evidence-note"><span className="eyebrow">Illustrative learning example</span><h3>Show evidence of database migrations.</h3><p>A backend role sample can reveal a skill you haven’t demonstrated yet. Build a small API, add a database migration, then document how to apply and roll it back.</p><div><Check size={17}/> A clear milestone for your next project</div></div>
    </section>
    <section className="section section-muted"><div className="container-wide editorial-grid"><div className="section-intro"><span className="eyebrow"><ShieldCheck size={16}/> Trust and privacy</span><h2>Keep the evidence and the decision in view.</h2></div>
      <div className="editorial-text"><p>Opportunity records show where the information came from. Missing details and warnings are prompts to check the original listing. Your profile and uploaded documents are private workspace data.</p><p>Agent turns require consent. External integrations use approved account access, and you decide when to apply.</p><Link href="/privacy" className="text-link">Read about data and permissions <ArrowUpRight size={16}/></Link></div>
    </div></section>
    <section className="section container-wide editorial-grid"><div className="section-intro"><span className="eyebrow">Access</span><h2>Available in private beta.</h2></div><div className="editorial-text"><p>Use an access token from your NextWork operator to sign in. Public plans and billing are unavailable during the beta.</p><Link href="/pricing" className="text-link">See beta access details <ArrowUpRight size={16}/></Link></div></section>
    <section className="section section-muted"><div className="container-wide editorial-grid"><div className="section-intro"><span className="eyebrow">Help</span><h2>Frequently asked questions.</h2></div><FAQ/></div></section>
    <section className="section container-wide closing"><h2>Take your next step.</h2><p>Start with the opportunities that fit your goals.</p><Link href="/signup" className="button primary">Get started <ArrowRight size={17}/></Link></section>
  </>;
}
