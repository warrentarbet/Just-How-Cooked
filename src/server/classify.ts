import type { Family, Sector } from "../lib/types";
import { norm } from "./text";

type Rule<T> = readonly [T, RegExp];

const ROLE_RULES: readonly Rule<Family>[] = [
  ["data", /\b((ai|ml|machine learning) (research\w*|scien\w*|engineer\w*)|prompt engineer\w*)\b/],
  ["science", /\bclinical research\b/],
  ["education", /\b(school (counsel\w*|psycholog\w*)|instructional design\w*|curriculum)\b/],
  ["government", /\b(law enforcement|police|sheriff|detective|corrections|parole|probation|social work\w*|caseworker|(health|public) policy|foreign service|diplomat\w*)\b/],
  ["service", /\b(security (guard|officer)|retail|sales associate|store (manager|associate|clerk)|cashier|flight attendant|delivery driver)\b/],
  ["ops", /\b(data entry|(operations|ops) analyst|warehouse|forklift|fulfillment)\b/],
  ["marketing", /\b(product marketing|marketing analyst|market research\w*|growth market\w*)\b/],
  ["service", /\b(event|wedding|party) (planner|coordinator)\b/],
  ["sales", /\b(sales engineer|real estate|realtor|leasing|customer service|call center)\b/],
  ["finance", /\bfinancial (analyst|advisor|planner)\b/],
  ["consulting", /\b(business analyst|(it|technology|tech) consultant)\b/],
  ["creative", /\b(graphic|visual|motion|fashion|interior|game|art) design\w*\b/],
  ["science", /\bresearch scientist\b/],
  ["swe", /\bcto\b/],
  ["finance", /\bcfo\b/],
  ["marketing", /\bcmo\b/],
  ["it", /\b(cio|ciso)\b/],
  ["hr", /\bchro\b/],
  ["ops", /\bcoo\b/],
  ["sales", /\b(account (executive|manager|rep\w*|director)|sales|salesperson|salesman|saleswoman|business development|bdr|sdr|customer success)\b/],
  ["data", /\bdata (scien\w*|engineer\w*|analy\w*|architect\w*|model\w*|annotat\w*|label\w*)\b/],
  ["product", /\b(product (manager|owner|design\w*|lead|analyst|management|ops)|pm|apm|tpm|ux|ui ?ux|ui designer|ui design|user (experience|research\w*|interface)|interaction design\w*|program manager)\b/],
  ["swe", /\b(software|developer|programmer|coder|coding|swe|sde|front ?end|back ?end|full ?stack|web dev\w*|ios|android|mobile (engineer\w*|dev\w*)|game (dev\w*|programmer|engineer\w*)|embedded|firmware|computer scien\w*)\b/],
  ["it", /\b(it|information technology|help ?desk|desktop support|tech support|technical support|sys ?admin\w*|systems? admin\w*|network\w*|cyber\w*|security|infosec|soc|cloud|devops|sre|site reliability|platform engineer\w*|database admin\w*|dba|server (admin\w*|engineer\w*)|data center|penetration|pen ?test\w*|solutions architect)\b/],
  ["data", /\b(data|machine learning|deep learning|ml|ai|artificial intelligence|llm|nlp|computer vision|analytics|business intelligence|bi|statistic\w*|quantitative research\w*)\b/],
  ["accounting", /\b(accountant\w*|accounting|accounts (payable|receivable)|audit\w*|cpa|tax|taxes|taxation|bookkeep\w*|controller|comptroller|payroll|billing)\b/],
  ["finance", /\b(invest\w*|bank\w*|financ\w*|trader|trading|equity|hedge|portfolio|wealth|asset management|quant\w*|actuar\w*|underwrit\w*|credit|risk analyst|venture|vc|private equity|mergers|m and a|treasury|fp and a|loan officer|teller|insurance|fintech)\b/],
  ["marketing", /\b(marketing|marketer|brand\w*|content (strateg\w*|market\w*|manager)|seo|sem|social media|communications?|comms|pr|public relations|growth|advertis\w*|media (buyer|planner)|community manager)\b/],
  ["consulting", /\b(consult\w*|strategy|strategist|management analyst|advisory|ceo|founder|co ?founder|entrepreneur|president|chief)\b/],
  ["hr", /\b(hr|human resources?|recruit\w*|talent|people (ops|operations|partner)|benefits|compensation|hrbp|onboarding)\b/],
  ["legal", /\b(lawyer|attorney|legal|paralegal|counsel|compliance|law|judge|(law|court|judicial) clerk|litigat\w*|solicitor|notary)\b/],
  ["healthcare", /\b(nurs\w*|rn|lpn|cna|doctor|physician\w*|surgeon|medical|medic|dentist|dental|pharmac\w*|therap\w*|clinical|clinician|health\w*|hospital|emt|paramedic|radiolog\w*|sonograph\w*|veterinar\w*|vet tech|optometr\w*|psychiatr\w*|psychologist|counselor|caregiver|midwife|anesthes\w*|phlebotom\w*|dietitian|nutritionist)\b/],
  ["science", /\b(scien\w*|research\w*|biolog\w*|chemist\w*|physicist|physics|lab|laboratory|geolog\w*|ecolog\w*|botan\w*|zoolog\w*|microbiolog\w*|neurosci\w*|astronom\w*|postdoc\w*|phd|epidemiolog\w*|genetic\w*)\b/],
  ["engineering", /\b((mechanical|civil|electrical|chemical|aerospace|industrial|manufacturing|structural|biomedical|nuclear|petroleum|mining|environmental|materials|hardware|automotive|robotics|process|quality) engineer\w*|drafter|drafting|cad|architect)\b/],
  ["creative", /\b(writer|author|journalist|reporter|editor|copywrit\w*|artist|illustrat\w*|animat\w*|graphic\w*|designer|photograph\w*|videograph\w*|video|film\w*|cinematograph\w*|actor|actress|musician|singer|composer|producer|dj|content creator|creator|influencer|youtuber|streamer|podcast\w*|dancer|comedian|tattoo\w*)\b/],
  ["education", /\b(teach\w*|professor|lecturer|tutor\w*|instructor|educat\w*|principal|faculty|dean|academic|librarian|school|coach|substitute|paraprofessional)\b/],
  ["government", /\b(polic(y|ies)|government|govt|public (sector|servant|service|administration)|civil serv\w*|nonprofit|non profit|ngo|legislat\w*|congress\w*|senat\w*|ambassador|planner|politic\w*|campaign|federal|military|army|navy|air force|marines?|soldier|firefighter|grant\w*|fundrais\w*|advocate|organizer|mayor|intelligence analyst)\b/],
  ["trades", /\b(electrician|plumb\w*|weld\w*|carpent\w*|hvac|mechanic|technician|construction|lineman|lineworker|machinist|truck driver|driver|cdl|trucker|landscap\w*|roof\w*|mason\w*|painter|installer|operator|farm\w*|fisher\w*|pilot|apprentice|contractor|handyman|janitor|custodian|maintenance|laborer|logger|miner|rancher)\b/],
  ["service", /\b(barista|waiter|waitress|server|bartender|line cook|cook|chef|host|hostess|busser|dishwasher|crew member|shift (lead|manager)|front desk|concierge|housekeep\w*|hospitality|hotel|restaurant|fast food|food service|valet)\b/],
  ["ops", /\b(operations|ops|supply chain|logistic\w*|procurement|purchasing|buyer|project (manager|coordinator)|admin\w*|assistant|coordinator|office|receptionist|secretary|scheduler|dispatcher|inventory|clerk)\b/],
];

const FIELD_RULES: readonly Rule<Family>[] = [
  ["swe", /\b(computer scien\w*|software|computer engineering|programming|web dev\w*|game dev\w*|computer programming)\b/],
  ["data", /\b(data scien\w*|data analytics|statistic\w*|analytics|artificial intelligence|machine learning|mathemat\w*|applied math\w*)\b/],
  ["it", /\b(information (technology|systems|science|security)|cyber\w*|network\w*|computer information|computer systems)\b/],
  ["accounting", /\b(accounting|accountancy|taxation)\b/],
  ["finance", /\b(financ\w*|economics?|actuarial|banking|investments?|insurance)\b/],
  ["marketing", /\b(marketing|advertising|public relations|communications?|digital media)\b/],
  ["hr", /\b(human resources?|labor relations|organizational (leadership|behavior))\b/],
  ["government", /\b(political|public (policy|administration|affairs)|international (relations|affairs)|social work|criminal justice|criminology|sociology|government|homeland security|urban (planning|studies))\b/],
  ["legal", /\b(law|legal|paralegal|jurisprudence)\b/],
  ["healthcare", /\b(nurs\w*|medic\w*|health\w*|pharm\w*|dental|dentistry|kinesiology|exercise science|nutrition|dietetics|physical therapy|occupational therapy|physician|psycholog\w*|radiolog\w*|respiratory|sonography|veterinary|counseling)\b/],
  ["engineering", /\b(engineer\w*|architecture|construction management)\b/],
  ["science", /\b(biolog\w*|biochem\w*|chemi\w*|physics|geolog\w*|geoscien\w*|environmental scien\w*|neuroscien\w*|zoolog\w*|ecology|astronom\w*|marine|microbiolog\w*|genetic\w*|science|sciences)\b/],
  ["education", /\b(education|teaching|teacher|pedagogy|curriculum)\b/],
  ["creative", /\b(art|arts|design|film|music|theat\w*|drama|english|writing|journalism|photograph\w*|animation|media|creative|literature|dance|fashion|graphic)\b/],
  ["service", /\b(culinary|hospitality|hotel|restaurant|tourism|baking|pastry)\b/],
  ["trades", /\b(welding|electrician|hvac|automotive|plumbing|aviation|diesel|carpentry|cosmetology|precision production|mechanics?)\b/],
  ["ops", /\b(business|management|supply chain|logistics|operations|administration|entrepreneurship)\b/],
];

const SECTOR_RULES: readonly Rule<Sector>[] = [
  ["ai", /\b(ai|artificial intelligence|machine learning|neural|robotics)\b/],
  ["public", /\b(university|college|school|district|county|city of|state of|department|agency|government|federal|national guard|army|navy|air force|marines?|police|ministry|bureau|commission|authority|nonprofit|foundation|usps|nasa)\b/],
  ["finance", /\b(bank\w*|capital|financial|finance|securities|invest\w*|trading|insurance|credit union|credit|asset management|holdings|fund|funds|wealth|lending|payments|fintech)\b/],
  ["healthcare", /\b(health\w*|hospital|medical|medicine|pharma\w*|clinic|clinics|biotech|therapeutics|bio|dental)\b/],
  ["consulting", /\b(consult\w*|advisory|advisors|associates|partners)\b/],
  ["media", /\b(media|news|studios?|entertainment|records|publishing|press|games|gaming|pictures|productions|magazine|radio|tv|television|broadcast\w*)\b/],
  ["transport", /\b(airlines?|airways|logistics|freight|shipping|rail\w*|transit|transport\w*|trucking|delivery|aviation)\b/],
  ["industrial", /\b(manufactur\w*|industries|industrial|energy|oil|gas|steel|chemicals?|aerospace|defense|construction|engineering|motors|automotive|electric|power|mining|materials)\b/],
  ["consumer", /\b(foods?|restaurants?|cafe|coffee|grill|pizza|burgers?|store|stores|retail|brands|apparel|clothing|beverages?|market|mart|shop|boutique|bakery|bar|kitchen)\b/],
  ["tech", /\b(software|tech\w*|systems|digital|cloud|data|apps?|online|web|net|computing|computer|cyber|io|labs?|startup)\b/],
];

function first<T>(rules: readonly Rule<T>[], text: string): T | null {
  const t = norm(text);
  if (!t) return null;
  for (const [v, re] of rules) if (re.test(t)) return v;
  return null;
}

export const DEFAULT_FAMILY: Family = "ops";

export function roleFamily(role: string, sector: Sector | null): Family | null {
  const hit = first(ROLE_RULES, role);
  if (hit) return hit;
  if (/\b(engineer\w*|engineering)\b/.test(norm(role))) return sector === "tech" || sector === "ai" ? "swe" : "engineering";
  if (/\banalyst\b/.test(norm(role))) return "data";
  return null;
}

export function fieldFamily(degree: string): Family | null {
  return first(FIELD_RULES, degree);
}

export function guessSector(company: string): Sector | null {
  return first(SECTOR_RULES, company);
}
