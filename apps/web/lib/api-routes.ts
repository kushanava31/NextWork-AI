const id="[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const routes:Record<string,RegExp[]> = {
  GET:[
    /^(?:profile|documents|opportunities|recommendations|learning-plan|applications|notifications|integrations|agent\/runs)$/,
    /^auth\/me$/,
    /^account\/export$/, /^beta\/feedback$/,
    /^career\/(?:market|gaps|search)$/,
    new RegExp(`^(?:documents|applications|approval-requests)/${id}$`),
    new RegExp(`^opportunities/${id}(?:/trust)?$`),
    new RegExp(`^agent/runs/${id}(?:/events)?$`),
  ],
  PUT:[/^profile(?:\/preferences)?$/, /^integrations\/workflows\/(?:gmail|calendar|recommendations|reminders|briefing)$/, /^beta\/feedback$/],
  PATCH:[/^profile\/evidence$/,new RegExp(`^documents/${id}/facts$`)],
  POST:[/^(?:profile\/projects|documents|applications|agent\/runs|account\/deletion)$/,new RegExp(`^applications/${id}/manual-submission$`),new RegExp(`^approval-requests/${id}/approve$`)],
  DELETE:[/^integrations\/(?:gmail|calendar)$/],
};
export function supported(method:string,path:string) {
  return Boolean(routes[method]?.some(pattern=>pattern.test(path)));
}
