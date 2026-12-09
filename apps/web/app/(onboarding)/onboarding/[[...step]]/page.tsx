import { notFound } from "next/navigation";
import { Onboarding } from "@/components/workspace/onboarding";
import { onboardingSteps } from "@/lib/onboarding";
export default async function Page({params}:{params:Promise<{step?:string[]}>}){
  const {step}=await params;
  if(step&& (step.length!==1||!onboardingSteps.some(([name])=>name===step[0])))notFound();
  return <Onboarding step={step?.[0]}/>;
}
