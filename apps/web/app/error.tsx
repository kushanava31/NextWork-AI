"use client";
import Link from "next/link";
export default function ErrorPage({reset}:{error:Error;reset:()=>void}){return <main id="main-content" className="container-wide editorial-page"><h1>Could not load this page</h1><p>Try again or return to the homepage.</p><div className="button-row"><button className="button primary" onClick={reset}>Try again</button><Link href="/" className="button secondary">Go to homepage</Link></div></main>;}
