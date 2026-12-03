"""Compact skills lexicon used for evidence-based (non-LLM) extraction. `name|alias|alias`.

It is intentionally broad rather than deep; skills the user lists on their own profile are always added to
the matcher at runtime, so niche skills are still recognised.
"""
_RAW = {
    "technical": """
python|py; javascript|js; typescript|ts; java; c#|csharp|c sharp; c++|cpp; go|golang; rust; ruby; php; swift; kotlin;
scala; r; sql; nosql; html; css; sass; bash|shell scripting; powershell; matlab; perl; dart; elixir; haskell; lua;
react|react.js|reactjs; next.js|nextjs; vue|vue.js; angular; svelte; node.js|nodejs|node; express; django; flask;
fastapi; spring|spring boot; .net|dotnet|asp.net; rails|ruby on rails; laravel; graphql; rest api|rest apis|restful apis|restful api|rest;
grpc; microservices; websockets; tailwind css|tailwind; redux; jquery; webpack; vite;
postgresql|postgres; mysql; sqlite; mongodb|mongo; redis; elasticsearch; cassandra; dynamodb; snowflake; bigquery;
redshift; oracle database|oracle db; sql server|mssql; kafka; rabbitmq; airflow; dbt; spark|apache spark|pyspark;
hadoop; etl; data warehousing|data warehouse; data modeling|data modelling; data pipelines; databricks;
aws|amazon web services; azure|microsoft azure; gcp|google cloud|google cloud platform; docker; kubernetes|k8s;
terraform; ansible; jenkins; github actions; gitlab ci; ci/cd|continuous integration|continuous delivery; linux;
unix; nginx; serverless; lambda; cloudformation; helm; prometheus; grafana; datadog; splunk; observability;
site reliability|sre; devops; infrastructure as code;
machine learning|ml; deep learning; nlp|natural language processing; computer vision; pytorch; tensorflow;
scikit-learn|sklearn; pandas; numpy; llm|llms|large language models; generative ai|genai; rag|retrieval augmented generation;
mlops; statistics; statistical analysis; a/b testing|ab testing|experimentation; data analysis|data analytics;
data visualization|data visualisation; tableau; power bi|powerbi; looker; excel|microsoft excel; google analytics;
git; unit testing; test automation; selenium; playwright; cypress; jest; pytest; tdd|test-driven development;
qa|quality assurance; api design; system design; distributed systems; object-oriented programming|oop;
cybersecurity|information security|infosec; penetration testing; siem; iam|identity and access management;
networking; tcp/ip; firewalls; encryption; soc 2|soc2; iso 27001; gdpr; hipaa; pci dss; oauth; sso;
ios; android; react native; flutter; embedded systems; firmware; plc; scada; autocad; solidworks; cad; revit;
figma; sketch; adobe xd; photoshop|adobe photoshop; illustrator|adobe illustrator; indesign; after effects;
ui design; ux design|user experience design; user research; wireframing; prototyping; design systems;
interaction design; usability testing; accessibility|wcag; information architecture; visual design;
""",
    "domain": """
project management; program management; product management; agile; scrum; kanban; waterfall; jira; confluence;
asana; trello; roadmapping|product roadmap; stakeholder management; requirements gathering; business analysis;
process improvement; lean; six sigma; change management; risk management; vendor management; procurement;
supply chain|supply chain management; logistics; inventory management; operations management; quality control;
budgeting; forecasting; financial analysis; financial modeling|financial modelling; accounting; bookkeeping;
accounts payable; accounts receivable; payroll; auditing|audit; tax preparation|taxation; gaap; ifrs; quickbooks;
sap; erp; netsuite; oracle erp; reconciliation; financial reporting; variance analysis; fp&a;
sales; b2b sales; business development; account management; lead generation; cold calling; crm; salesforce;
hubspot; negotiation; contract negotiation; customer success; customer service|customer support; client relations|
client relationship management; upselling; pipeline management; territory management; retail; merchandising;
point of sale|pos; cash handling;
marketing; digital marketing; content marketing; seo|search engine optimization; sem|search engine marketing;
ppc|pay-per-click; social media marketing|social media; email marketing; marketing automation; copywriting;
content strategy; brand management|branding; market research; public relations|pr; event planning|event management;
google ads; meta ads|facebook ads; campaign management; growth marketing; product marketing;
recruiting|recruitment|talent acquisition; onboarding; employee relations; performance management; hris; workday;
compensation and benefits|benefits administration; training and development|learning and development; hr compliance;
teaching; curriculum development|curriculum design; lesson planning; classroom management; tutoring;
instructional design; e-learning; student assessment;
patient care; nursing; clinical research; electronic health records|ehr|emr; medical terminology; phlebotomy;
medication administration; cpr|bls; case management; care coordination; medical billing; medical coding|icd-10;
legal research; contract drafting|contract review; compliance; regulatory compliance|regulatory affairs; litigation;
paralegal; due diligence; intellectual property; policy analysis; grant writing; fundraising;
technical writing; documentation; editing; proofreading; translation; journalism; research; report writing;
data entry; scheduling; calendar management; office administration|administrative support; travel coordination;
records management; microsoft office|ms office; google workspace|g suite; typing;
construction management; blueprint reading; osha; hvac; electrical; plumbing; welding; carpentry; forklift;
machine operation; preventive maintenance; troubleshooting; quality inspection; safety compliance; manufacturing;
food safety; food preparation; inventory control; hospitality; housekeeping; driving|commercial driving; cdl;
""",
    "interpersonal": """
communication|communication skills; written communication; verbal communication; leadership; team leadership|
people management|team management; mentoring|mentorship; coaching; collaboration|teamwork; cross-functional
collaboration|cross-functional; problem solving|problem-solving; critical thinking; analytical skills|analytical
thinking; time management; organization|organizational skills; attention to detail|detail-oriented; adaptability;
creativity; conflict resolution; decision making|decision-making; presentation skills|public speaking;
strategic planning|strategic thinking; prioritization; multitasking; interpersonal skills; empathy;
customer focus|customer-focused; initiative|self-starter; accountability|ownership; facilitation; training;
relationship building; emotional intelligence; work ethic; independence|working independently;
""",
    "language": """
english; spanish; french; german; mandarin|chinese; hindi; punjabi; arabic; portuguese; japanese; korean; italian;
russian; dutch; bilingual;
""",
}


def load() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for cat, blob in _RAW.items():
        for item in blob.replace("\n", " ").split(";"):
            names = [n.strip() for n in item.split("|") if n.strip()]
            if not names:
                continue
            out[names[0]] = {"category": cat, "aliases": names}
    return out


LEXICON = load()
