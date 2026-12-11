"use client";

import { useEffect,useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

export function EmailForm(){
  const [purpose,setPurpose]=useState("login");
  const [code,setCode]=useState("");
  const [pending,setPending]=useState(false);
  const [message,setMessage]=useState("");
  const router=useRouter();
  useEffect(()=>{
    const parsed=new URLSearchParams(window.location.hash.slice(1)).get("code");
    if(parsed&&/^[A-Za-z0-9_-]{43}$/.test(parsed)){
      const timer=window.setTimeout(()=>{setCode(parsed);history.replaceState(null,"",location.pathname);},0);
      return ()=>window.clearTimeout(timer);
    }
  },[]);
  async function act(value:Record<string,string|boolean>){
    setMessage("");setPending(true);
    try{
      const response=await fetch("/api/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(value)});
      if(!response.ok){const body=await response.json();setMessage(body.error?.message??"The request could not be completed.");return;}
      if(code){
        const result=await response.json();
        router.replace(result.newAccount?"/onboarding/profile":"/app/dashboard");router.refresh();return;
      }
      setMessage("If that address is eligible, a link will arrive by email.");
    }catch{setMessage("Could not reach the sign-in service.");}
    finally{setPending(false);}
  }
  return code?<><button type="button" className="button primary" disabled={pending} onClick={()=>void act({code})}>Confirm email sign-in</button>{message&&<p role="status">{message}</p>}</>:<>
  <form className="form-grid" onSubmit={event=>{event.preventDefault();const form=new FormData(event.currentTarget);void act({email:String(form.get("email")),purpose,consent:form.has("consent"),analytics_opt_in:form.has("analytics")});}}>
    <label className="field">Email address<input name="email" type="email" maxLength={254} required autoComplete="email"/></label>
    <label className="field">Account action<select value={purpose} onChange={event=>setPurpose(event.target.value)}><option value="login">Sign in</option><option value="register">Register with an invitation</option><option value="recover">Recover access and revoke other sessions</option></select></label>
    {purpose==="register"&&<><p>This invitation-only experiment is for adults. Catalogue coverage varies by authorized source. Employer applications are manual. You can send feedback, export your data or leave from Settings → Privacy.</p><label className="check-label"><input name="consent" type="checkbox" required/>I agree to the beta data terms. <Link href="/privacy" className="text-link">Read privacy notice</Link></label><label className="check-label"><input name="analytics" type="checkbox"/> Share optional beta activity events. You can withdraw in Privacy settings.</label></>}
    <button className="button primary" disabled={pending}>Email me a sign-in link</button>
    {message&&<p role="status">{message}</p>}
  </form></>;
}
