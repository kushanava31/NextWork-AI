"use client";

import { ArrowUpRight, BriefcaseBusiness, CodeXml, GraduationCap, Search, Sparkles } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useState, type CSSProperties } from "react";
import styles from "./career-crowd-hero.module.css";

const rows = [
  { depth: "rear", people: [8, 2, 5, 11, 16, 6, 9, 3, 15, 12, 1, 7] },
  { depth: "middle", people: [3, 12, 7, 10, 2, 14, 8, 5, 1, 16, 6] },
  { depth: "front", people: [9, 4, 13, 6, 15, 2, 11, 5, 7, 10] },
] as const;

const routeToListing = "M600 43 C494 43 402 119 296 236";
const routeToMatch = "M600 43 C735 37 814 134 900 274";

const conversations = [
  { text: "Bhai, internship dhund raha hoon", icon: Search },
  { text: "Aaj portfolio update karna hai", icon: CodeXml },
  { text: "Can NextWork AI help me find my first job?", icon: Sparkles },
  { text: "Shortlisting roles that match my projects", icon: CodeXml },
  { text: "Kal interview hai, prep shuru!", icon: GraduationCap },
  { text: "Imagine landing my first job!", icon: Sparkles },
];

const students = [
  { portraits: [13, 7, 4], position: "left", prop: "backpack" },
  { portraits: [10, 5, 9], position: "center", prop: "laptop" },
  { portraits: [14, 15, 12], position: "right", prop: "notebooks" },
] as const;

type StudentProp = (typeof students)[number]["prop"];

function CampusGear({ kind }: { kind: StudentProp }) {
  return (
    <svg className={styles.gear} viewBox="0 0 100 100" fill="#eee" stroke="#161616" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {kind === "backpack" && <>
        <path d="M20 53q1-7 8-9 10-2 18 11l-6 3q-8-12-14-8l-2 7z" fill="#d2d2d2" />
        <path d="M14 68q1-13 15-13 10 0 14 9l6 27q-3 5-20 6L13 94q-4-2-3-8z" fill="#bdbdbd" />
        <path d="M14 80q9-3 19 0l1 12q-8 3-20 0z" fill="#e7e7e7" />
        <path d="M18 83h11M36 60q8 15 8 29M15 74q7-3 17-2" fill="none" />
      </>}
      {kind === "laptop" && <>
        <path d="m28 68 43-4 7 25-43 6z" fill="#d0d0d0" />
        <path d="m35 95 43-6 7 3-44 7-12-3z" />
        <circle cx="53" cy="80" r="2.7" fill="#f9f9f9" />
      </>}
      {kind === "notebooks" && <>
        <path d="m53 74 27-6 7 24-29 6z" fill="#aaa" />
        <path d="m45 70 28-6 7 24-29 8z" />
        <path d="m49 71 6 20m3-15 10-2m-8 7 8-2M45 75l6-1m-4 8 6-1m-4 8 6-1" fill="none" />
      </>}
    </svg>
  );
}

function Portrait({ number, gear }: { number: number; gear?: StudentProp }) {
  const file = String(number).padStart(2, "0");

  return <>
    <Image unoptimized loading="eager" src={`/peeps/${file}.svg`} width={240} height={324} alt="" />
    {gear && <CampusGear kind={gear} />}
  </>;
}

export function CareerCrowdHero() {
  const [cast, setCast] = useState<{ number: number; message: (typeof conversations)[number] }[]>(() => students.map(({ portraits }, index) => ({
    number: portraits[0],
    message: conversations[index],
  })));

  useEffect(() => {
    // Keep the server render stable before sampling portraits and distinct messages.
    const frame = requestAnimationFrame(() => {
      const pool = [...conversations];
      setCast(students.map(({ portraits }) => ({
        number: portraits[Math.floor(Math.random() * portraits.length)],
        message: pool.splice(Math.floor(Math.random() * pool.length), 1)[0],
      })));
    });
    return () => cancelAnimationFrame(frame);
  }, []);

  function refreshMessage(index: number) {
    const sample = Math.random();
    setCast(current => {
      const available = conversations.filter(message => current.every(student => student.message !== message));
      const message = available[Math.floor(sample * available.length)];
      return current.map((student, slot) => slot === index ? { ...student, message } : student);
    });
  }

  return (
    <section className={styles.hero} aria-labelledby="career-hero-title">
      <div className={styles.copy}>
        <span className={styles.eyebrow}>Built for early careers in India</span>
        <h1 id="career-hero-title">Find your next role. <em>Know why it fits.</em></h1>
        <p>Find internships and entry-level jobs, see how your skills match, and follow each opportunity back to its source.</p>
        <div className={styles.actions}>
          <Link href="/signup" className={`button primary ${styles.start}`}>Get started <ArrowUpRight size={16} /></Link>
          <Link href="#product" className="button secondary">Explore the product</Link>
        </div>
      </div>

      <div className={styles.stage}>
        <div className={styles.portraits} aria-hidden="true">
          <div className={styles.crowd}>
            {rows.map(({ depth, people }) => (
              <div key={depth} className={`${styles.row} ${styles[depth]}`}>
                <div className={styles.track}>
                  {[0, 1].map(copy => (
                    <div className={styles.group} key={copy}>
                      {people.map((number, index) => (
                        <div key={number} className={styles.person} style={{
                          "--variation": [0, 15, 5, 23, 8][index % 5] + "px",
                          "--direction": index % 3 === 1 ? -1 : 1,
                        } as CSSProperties}>
                          <Portrait number={number} gear={index % 3 === 0 ? students[(index / 3) % students.length].prop : undefined} />
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>

          {students.map(({ position, prop }, index) => (
            <div key={position} className={`${styles.subject} ${styles[position]}`}>
              <Portrait number={cast[index].number} gear={prop} />
            </div>
          ))}
        </div>

        <svg className={styles.routes} viewBox="0 0 1200 400" preserveAspectRatio="none" aria-hidden="true">
          <path className={styles.routeBase} d={routeToListing} />
          <path className={styles.routeBase} d={routeToMatch} />
          <path className={styles.routePulse} d={routeToListing} pathLength={100} />
          <path className={`${styles.routePulse} ${styles.replyPulse}`} d={routeToMatch} pathLength={100} />
          <g className={styles.travellers}>
            <g>
              <rect x="-10" y="-7" width="20" height="14" rx="3" />
              <path d="m-9-4 9 6 9-6" />
              <animateMotion path={routeToListing} dur="4s" repeatCount="indefinite" />
            </g>
            <circle r="5">
              <animateMotion path={routeToMatch} dur="5s" repeatCount="indefinite" keyPoints="1;0" keyTimes="0;1" calcMode="linear" />
            </circle>
          </g>
        </svg>

        <span className={styles.beacon} aria-hidden="true"><BriefcaseBusiness size={25} strokeWidth={1.8} /></span>

        <ul className={styles.conversations} aria-label="Fictional student conversations">
          {students.map(({ position }, index) => {
            const { icon: Icon, text } = cast[index].message;
            return (
              <li key={position} className={`${styles.signal} ${styles[position]}`}>
                <div className={styles.bubble} onAnimationIteration={() => refreshMessage(index)}>
                  <Icon size={15} aria-hidden="true" />
                  <span>{text}</span>
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
