const id="[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}";
const feedback=new RegExp(`^career/feedback/(?:opportunity|project|application)/${id}$`);
const workspaceItem=/^workspace\/items\/(?:preferences|calendar|resume|interview|message)\/[a-zA-Z0-9_-]{1,80}$/;
const routes:Record<string,RegExp[]> = {
  GET:[
    /^(?:profile|documents|opportunities|programmes|application-capabilities|recommendations|learning-plan|applications|notifications|integrations|agent\/runs)$/,
    /^workspace\/(?:deadlines|items\/(?:preferences|calendar|resume|interview|message))$/,
    new RegExp(`^workspace/(?:interview|resume|communication)/${id}$`),
    new RegExp(`^documents/${id}/original$`),
    feedback, /^auth\/(?:me|consent)$/, /^source-admin\/(?:boards|coverage)$/,
    /^account\/export$/, /^beta\/(?:feedback|analytics|admin\/(?:metrics|invites|reports))$/,
    /^career\/(?:market|gaps|search|evidence|saved)$/,
    new RegExp(`^(?:documents|applications|approval-requests)/${id}$`),
    new RegExp(`^opportunities/${id}(?:/trust)?$`),
    new RegExp(`^agent/runs/${id}(?:/events)?$`),
  ],
  PUT:[workspaceItem,/^integrations\/mail\/[0-9a-f]{64}$/,/^source-admin\/boards\/[a-z0-9_-]{1,200}\/permission$/,/^profile(?:\/preferences)?$/, /^integrations\/workflows\/(?:gmail|calendar|recommendations|reminders|briefing)$/, /^beta\/(?:feedback|analytics)$/,new RegExp(`^beta/judgments/${id}$`)],
  PATCH:[feedback,/^profile\/evidence$/,new RegExp(`^documents/${id}/facts$`)],
  POST:[/^beta\/(?:events|reports|admin\/invites)$/,/^workspace\/(?:import|github\/import)$/,/^integrations\/google\/(?:gmail|calendar)\/start$/,/^source-admin\/programme-sources(?:\/[a-z0-9_-]{1,90}\/intake)?$/,/^(?:profile\/projects|documents|applications|agent\/runs|account\/deletion)$/,new RegExp(`^agent/runs/${id}/cancel$`),new RegExp(`^applications/${id}/manual-submission$`),new RegExp(`^approval-requests/${id}/approve$`)],
  DELETE:[new RegExp(`^beta/admin/invites/${id}$`),workspaceItem,/^integrations\/mail\/data$/,/^auth\/sessions$/,feedback,new RegExp(`^agent/runs/${id}$`),/^integrations\/(?:gmail|calendar)$/],
};
export function supported(method:string,path:string) {
  return Boolean(routes[method]?.some(pattern=>pattern.test(path)));
}
