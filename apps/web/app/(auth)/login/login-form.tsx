"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";

const schema=z.object({token:z.string().trim().regex(/^nm_[A-Za-z0-9_-]{43}$/,"Enter a valid access token issued by your operator.")});
export function LoginForm() {
  const router=useRouter();
  const [message,setMessage]=useState("");
  const {register,handleSubmit,formState:{errors,isSubmitting},reset}=useForm({resolver:zodResolver(schema)});
  const submit=handleSubmit(async values=>{
    setMessage("");
    try{
      const response=await fetch("/api/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(values)});
      const body=await response.json();
      if(!response.ok){setMessage(body.error?.message??"Sign-in failed.");return;}
      reset();router.replace("/app/dashboard");router.refresh();
    }catch{setMessage("Could not reach NextWork. Check your connection.");}
  });
  return <form onSubmit={submit} noValidate><label className="field">Access token<input type="password" autoComplete="off" spellCheck={false} {...register("token")} aria-invalid={Boolean(errors.token)} aria-describedby="token-help"/></label>
    <p id="token-help" className={errors.token?"error-text":"muted"}>{errors.token?.message??"Use the token issued by your NextWork operator."}</p>
    {message&&<p className="error-text" role="alert">{message}</p>}
    <button className="button primary" disabled={isSubmitting}>{isSubmitting?"Signing in…":"Sign in"}</button>
  </form>;
}
