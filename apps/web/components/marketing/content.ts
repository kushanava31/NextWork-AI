export const features = [
  { id:"discovery", title:"Opportunity discovery", description:"Find early-career listings from Greenhouse, Lever and Ashby. Narrow the catalogue by city, career stage and explicit India eligibility.", route:"/app/discover" },
  { id:"skill-matching", title:"Evidence-based matching", description:"Compare role requirements with reviewed skills and projects, and see the evidence behind the ranking.", route:"/app/career/skills" },
  { id:"trust", title:"Internship quality checks", description:"Inspect freshness, source attribution and missing details. Use the findings to decide what to verify yourself.", route:"/app/discover/internships" },
  { id:"career-intelligence", title:"Career intelligence", description:"Explore a sampled role market, see where evidence is missing, and find a project that could close the gap.", route:"/app/career/market-intelligence" },
  { id:"assisted-applications", title:"Assisted applications", description:"Prepare a reviewable draft with details from your profile. Complete the application on the employer’s original site.", route:"/app/applications" },
  { id:"application-tracker", title:"Application tracker", description:"Record your submissions and review available follow-up, interview and recruitment signals in one place.", route:"/app/applications" },
];
export const steps = [
  ["Build your profile", "Add your résumé, preferences and the projects you can show someone."],
  ["Discover relevant roles", "Narrow your search and check the source and eligibility of the listings you find."],
  ["Understand your gaps", "Compare your evidence with role requirements and pick a project to build next."],
  ["Prepare and track", "Review your draft, apply on the employer site, and keep a record of the outcome."],
];
export const faq = [
  ["Which opportunities are covered?", "The current catalogue reads supported job boards from Greenhouse, Lever and Ashby. Coverage depends on the configured employer boards and the latest observation. Hackathon and research opportunity feeds are currently unavailable."],
  ["Does NextWork submit applications for me?", "Real listings use a manual handoff. NextWork prepares a draft you can review before you continue on the employer’s website."],
  ["How are my résumé and profile used?", "Uploads feed the private profile and evidence workflow. Reviewed facts contribute to career intelligence. The workspace provides controls for reviewing extracted facts, account access and integration permissions."],
  ["What does the assistant do?", "With your approval, it can research the catalogue and your career context through approved tools. The workspace shows tool activity and sourced results."],
  ["How does MCP work?", "NextWork supports a profile-bound MCP server over local STDIO. Remote public MCP access is unavailable."],
  ["Can I start a subscription?", "NextWork is currently a private beta. Public plans and billing are unavailable."],
];
