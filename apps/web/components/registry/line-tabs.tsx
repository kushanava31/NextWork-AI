"use client";

// Underline variant adapted from Origin UI's Tabs with Line via 21st.dev, MIT.
import { Tabs } from "radix-ui";

export const LineTabs = Tabs.Root;
export const LineTabList = Tabs.List;
export const LineTabPanel = Tabs.Content;
export function LineTab({ value, children }: {value:string; children:React.ReactNode}) {
  return <Tabs.Trigger className="relative rounded-none py-2 after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 data-[state=active]:bg-transparent data-[state=active]:shadow-none data-[state=active]:after:bg-primary line-tab" value={value}>{children}</Tabs.Trigger>;
}
