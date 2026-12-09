"use client";

// Radix disclosure with the shadcn Accordion anatomy reviewed in the component registry.
import { Accordion } from "radix-ui";
import { Plus } from "lucide-react";
import { faq } from "@/components/marketing/content";
export function FAQ() {
  return <Accordion.Root type="single" collapsible className="faq-list">
    {faq.map(([question, answer],i) => <Accordion.Item key={question} value={String(i)}>
      <Accordion.Header><Accordion.Trigger>{question}<Plus size={19}/></Accordion.Trigger></Accordion.Header>
      <Accordion.Content><p>{answer}</p></Accordion.Content>
    </Accordion.Item>)}
  </Accordion.Root>;
}
