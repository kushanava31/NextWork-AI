"use client";

import Link from "next/link";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { type ReactNode, useState } from "react";
import { ThemeButton } from "@/components/theme";

const nav = [
  { href: "/features", label: "Features" },
  { href: "/how-it-works", label: "How it works" },
  { href: "/for-students", label: "For students" },
  { href: "/pricing", label: "Pricing" },
];

export function Brand() {
  return <Link href="/" className="brand" aria-label="NextWork AI home"><span className="brand-mark"><ArrowUpRight size={16} strokeWidth={2.8} /></span><span>NextWork<span className="brand-ai"> AI</span></span></Link>;
}

export function PublicHeader() {
  const [open, setOpen] = useState(false);
  return <header className="public-header">
    <div className="container-wide header-row">
      <Brand />
      <nav aria-label="Main navigation" className="public-nav">{nav.map(({href,label}) => <Link key={href} href={href}>{label}</Link>)}</nav>
      <div className="header-actions">
        <ThemeButton />
        <Link href="/login" className="signin-link">Sign in</Link>
        <Link href="/signup" className="button primary header-cta">Get started <ArrowUpRight size={15}/></Link>
        <button className="icon-button mobile-toggle" aria-controls="mobile-navigation" aria-expanded={open} aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>{open ? <X size={20}/> : <Menu size={20}/>}</button>
      </div>
    </div>
    <nav id="mobile-navigation" hidden={!open} aria-label="Mobile navigation" className="container-wide mobile-nav" onKeyDown={(event) => {if (event.key === "Escape") setOpen(false);}}>
      {[...nav, {href:"/login",label:"Sign in"}, {href:"/signup",label:"Get started"}].map(({href,label}) => <Link key={href} href={href} onClick={() => setOpen(false)}>{label}</Link>)}
    </nav>
  </header>;
}

const footer = [
  { group:"Product", links:[["Features","/features"],["Opportunities","/opportunities"],["Career intelligence","/features#career-intelligence"],["Application tracker","/features#application-tracker"]] },
  { group:"Company", links:[["About","/about"],["Contact","/contact"],["Changelog","/changelog"]] },
  { group:"Resources", links:[["Help center","/help"],["Documentation","/help#documentation"],["FAQ","/help#faq"]] },
  { group:"Legal", links:[["Privacy","/privacy"],["Terms","/terms"],["Security","/privacy#security"]] },
];

export function PublicFooter() {
  return <footer className="public-footer"><div className="container-wide">
    <div className="footer-grid"><div><Brand/><p>A career workspace for students<br/>and early-career professionals in India.</p></div>
    {footer.map(({group,links}) => <div key={group}><h2>{group}</h2>{links.map(([label,href]) => <Link key={href} href={href}>{label}</Link>)}</div>)}</div>
    <div className="footer-bottom"><span>© {new Date().getUTCFullYear()} NextWork AI</span><span>Private beta</span></div>
  </div></footer>;
}

export function PublicShell({children}:{children:ReactNode}) {
  return <><PublicHeader/><main id="main-content">{children}</main><PublicFooter/></>;
}
