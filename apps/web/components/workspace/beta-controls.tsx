"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, json, type Schema } from "@/lib/api";
import { useBetaEvent } from "./beta-events";
import { Failure, State, useAccount, useAPI } from "./state";

type Feedback = Schema<"Feedback">;

function Rating({ name, label, value }: { name: string; label: string; value?: number | null }) {
  return <label className="field">{label}<select name={name} defaultValue={value ?? ""}>
    <option value="">Skip</option><option value="1">1 — Very low</option><option value="2">2 — Low</option>
    <option value="3">3 — Neutral</option><option value="4">4 — High</option><option value="5">5 — Very high</option>
  </select></label>;
}
const yesNo = [["yes", "Yes"], ["unsure", "Unsure"], ["no", "No"]];
function Choice({ name, label, value, options }: { name: string; label: string; value?: string | null; options: string[][] }) {
  return <label className="field">{label}<select name={name} defaultValue={value ?? ""}>
    <option value="">Skip</option>{options.map(([key, description]) => <option key={key} value={key}>{description}</option>)}
  </select></label>;
}

export function BetaFeedback() {
  const record=useBetaEvent();
  const saved = useAPI<Feedback | null>("beta/feedback");
  const cache = useQueryClient();
  const account = useAccount();
  const [missing, setMissing] = useState(false);
  const submit = useMutation({
    mutationFn: (data: FormData) => {
      const numeric = ["minutes_saved", "otherwise_missed", "relevance", "recommendation_satisfaction", "trust_usefulness", "career_usefulness"];
      const answers = Object.fromEntries(Array.from(data, ([key, value]) =>
        [key, value === "" ? null : numeric.includes(key) ? Number(value) : value]));
      return api<void>("beta/feedback", json("PUT", answers));
    },
    onSuccess: () => { record("feedback_submitted"); void cache.invalidateQueries({ queryKey: [account, "beta/feedback"] }); },
  });

  return <section className="workspace-panel stack-section">
    <h2>Private beta feedback</h2>
    <p>Share your experience from the past week. Every answer is optional. Saving replaces your earlier response.</p>
    <State query={saved}><form className="form-grid" onSubmit={event => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      if (Array.from(data.values()).every(value => value === "")) {
        setMissing(true);
        return;
      }
      setMissing(false);
      submit.mutate(data);
    }}>
      <label className="field">Minutes saved<input name="minutes_saved" type="number" min="0" max="1440" defaultValue={saved.data?.minutes_saved ?? ""}/></label>
      <label className="field">Opportunities you would otherwise have missed<input name="otherwise_missed" type="number" min="0" max="100" defaultValue={saved.data?.otherwise_missed ?? ""}/></label>
      <Rating name="relevance" label="Opportunity relevance" value={saved.data?.relevance}/>
      <Rating name="recommendation_satisfaction" label="Recommendation satisfaction" value={saved.data?.recommendation_satisfaction}/>
      <Rating name="trust_usefulness" label="Trust report usefulness" value={saved.data?.trust_usefulness}/>
      <Rating name="career_usefulness" label="Career recommendation usefulness" value={saved.data?.career_usefulness}/>
      <Choice name="preparation" label="Application preparation" value={saved.data?.preparation} options={[["completed","Prepared an application"],["blocked","Could not finish"],["not_attempted","Did not try"]]}/>
      <Choice name="interview" label="Interview outcome (voluntary)" value={saved.data?.interview} options={[["invited","Received an invitation"],["attended","Attended an interview"],["no_invitation","No invitation"]]}/>
      <Choice name="continue_using" label="Would keep using NextWork" value={saved.data?.continue_using} options={yesNo}/>
      <Choice name="willingness_to_pay" label="Would consider paying" value={saved.data?.willingness_to_pay} options={yesNo}/>
      <div><button type="submit" className="button primary" disabled={submit.isPending}>Save feedback</button></div>
    </form></State>
    {missing&&<p role="alert">Choose at least one question to answer.</p>}
    {submit.error&&<Failure error={submit.error}/>}
    {submit.isSuccess&&<p role="status">Feedback saved.</p>}
  </section>;
}

export function AccountData({ clearDevice }: { clearDevice: () => void }) {
  const [confirmation, setConfirmation] = useState("");
  const erase = useMutation({
    mutationFn: () => api<void>("account/deletion", json("POST", { confirmation })),
    onSuccess: () => { clearDevice(); window.location.assign("/login"); },
  });
  return <section className="workspace-panel stack-section">
    <h2>Your account data</h2>
    <p>Download your profile, extracted text, application history and other saved activity as NDJSON.</p>
    <a href="/api/backend/account/export" className="button secondary" download="nextmove-account.ndjson">Export account data</a>
    <hr/>
    <h3>Delete account</h3>
    <p>Disconnect active integrations first. Deletion removes your account and data from the live NextWork database. Encrypted backups expire on their retention schedule. Employer and Google records are managed separately.</p>
    <form className="form-grid" onSubmit={event => { event.preventDefault(); if (confirmation === "DELETE MY ACCOUNT") erase.mutate(); }}>
      <label className="field">Type DELETE MY ACCOUNT to confirm<input autoComplete="off" value={confirmation} onChange={event => setConfirmation(event.target.value)}/></label>
      <div><button className="button secondary" disabled={confirmation !== "DELETE MY ACCOUNT" || erase.isPending}>Delete my account</button></div>
    </form>
    {erase.error&&<Failure error={erase.error}/>}
  </section>;
}
