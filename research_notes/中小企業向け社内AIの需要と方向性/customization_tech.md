# Making a Claude- or Gemini-based assistant "company-specific" (what sellers call 学習させる), as of late 2026

Research date: 2026-11-29. Scope: what is and isn't technically possible: fine-tuning, RAG, long context, prompt caching, Agent Skills, tool use / MCP, Gemini File Search and grounding, and managed agent offerings. The notes also cover cost, maintenance and fit for a small company with a few hundred documents (manuals, price lists, past estimates, procedures, FAQs) and defined tasks (estimates, invoices, replies, procedures).

Source-access caveat: in this research session, docs.aws.amazon.com, ai.google.dev and docs.cloud.google.com could not be fetched directly because the network blocked them. Facts about AWS and Google came from search-engine result summaries of those official pages, with third-party pages as backup, and are marked as such. Anthropic facts were read directly from platform.claude.com, the official docs.

---

## Q1. Can a third party fine-tune Claude or Gemini today, and on which platforms and models?

### Takeaway
In practice, a small company cannot fine-tune any current Claude model in late 2026. The only fine-tuning path ever offered was Claude 3 Haiku on Amazon Bedrock (GA November 2024, US West Oregon only). That model was retired on Anthropic's API in April 2026, and secondary sources say it reached end of life on Bedrock in September 2026. No current Claude model (Haiku 4.5/5.5, Sonnet, Opus) is documented as tunable. Gemini can still be fine-tuned, but only on Google Cloud (Vertex AI, renamed "Gemini Enterprise Agent Platform" in April 2026). Supervised tuning there covers Gemini 2.5 Pro/Flash/Flash-Lite and newer Flash-class models such as 3.5 Flash and 3.1 Flash-Lite. The consumer/developer Gemini API (AI Studio) has offered no tuning since May 2025.

### Cited Findings
**Claude**
- Anthropic announced fine-tuning of Claude 3 Haiku in Amazon Bedrock as generally available in November 2024, in the US West (Oregon) AWS Region only. This source is from 2024 and may be outdated. — [Anthropic news: Fine-tune Claude 3 Haiku GA](https://www.anthropic.com/news/fine-tune-claude-3-haiku-ga); [AWS What's New, Nov 2024](https://aws.amazon.com/about-aws/whats-new/2024/11/fine-tuning-anthropics-claude-3-haiku-amazon-bedrock)
- On Anthropic-operated platforms, `claude-3-haiku-20240307` is listed as **Retired**: deprecated February 19, 2026 and retired April 20, 2026, with Claude Haiku 4.5 as the recommended replacement. The same page says Bedrock and Google-managed Vertex "set their own retirement schedules." — [Claude docs: Model deprecations](https://platform.claude.com/docs/en/about-claude/model-deprecations)
- Secondary sources say Claude 3 Haiku entered Legacy on Bedrock on March 10, 2026 and reached end of life in Oregon, its only fine-tuning region, on September 10, 2026. They also say "Claude Haiku 4.5 ... does not support fine-tuning" and that there is "no pathway to utilize Anthropic's current generation models through Bedrock customization." These are third-party pages, not confirmed against AWS docs. — [CallSphere blog (2026)](https://callsphere.ai/blog/vw8g-anthropic-claude-fine-tuning-patterns-bedrock-2026); [Ertas AI: Can you fine-tune Claude?](https://www.ertas.ai/blog/can-you-fine-tune-claude); a search summary also reported an EOL notice on [AWS ML blog post on Claude 3 Haiku fine-tuning](https://aws.amazon.com/blogs/machine-learning/fine-tune-anthropics-claude-3-haiku-in-amazon-bedrock-to-boost-model-accuracy-and-quality)
- The AWS Bedrock model card for Claude Haiku 5.5 covers endpoints and APIs (Converse, Invoke), and the search summary found no mention of fine-tuning in it. The page was not read directly. — [AWS Bedrock model card: Claude Haiku 5.5](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-5-5.html)
- Anthropic's own pricing page lists token, caching, batch, fast-mode, tool, code-execution and Managed Agents prices, but **no fine-tuning or custom-model SKU**. For high volume it points to "custom pricing arrangements" through sales. — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- Claude on Google Cloud: Anthropic's docs separate "Claude Models on Google Cloud (Google managed)" (Vertex AI) from "Claude Models on Google Cloud (Anthropic managed)". I found no documentation of fine-tuning Claude on either. — [Claude docs: Pricing, cloud platform section](https://platform.claude.com/docs/en/about-claude/pricing)

**Gemini**
- Google's tuning guidance on the developer API says: "With the deprecation of Gemini 1.5 Flash-001 in May 2025, we no longer have a model available which supports fine-tuning in the Gemini API", and that Google plans to bring tuning back in the future. Google staff on the forum point users to Vertex AI for tuning. — [Gemini API model tuning guidance](https://ai.google.dev/docs/model_tuning_guidance) (via search summary); [Google AI dev forum](https://discuss.ai.google.dev/t/gemini-api-fine-tuning-disabled/92763)
- Vertex AI supervised fine-tuning docs list `gemini-2.5-pro`, `gemini-2.5-flash` and `gemini-2.5-flash-lite`, with a training limit of 131,072 input+output tokens per example. A newer page under "Gemini Enterprise Agent Platform" adds **Gemini 3.5 Flash** (tuning endpoints us-central1 and europe-west4; CMEK not supported) and **Gemini 3.1 Flash-Lite**, whose tuned models serve only from US/EU multi-region endpoints. — [Vertex AI: About supervised fine-tuning](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini-supervised-tuning); [Agent Platform: Gemini supervised tuning](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-supervised-tuning) (both via search summary, not read directly)
- A third-party tracker says "fine-tuning is not offered in the Gemini API or AI Studio; 4 offerings remain on Vertex AI." It lists supervised tuning for Gemini 3.5 Flash, 3.1 Flash-Lite, 2.5 Pro, 2.5 Flash-Lite and 2.5 Flash. — [DevelopersDigest: Google fine-tuning](https://www.developersdigest.tech/models/fine-tuning/google)
- A developer reported that models they had fine-tuned on the Gemini 1.5 Flash-001 base could no longer be called after that base was deprecated. This is a single forum report, not an official statement. — [Google AI dev forum](https://discuss.ai.google.dev/t/gemini-api-fine-tuning-disabled/92763) (via search summary)
- Google announced "Gemini Enterprise Agent Platform" on April 22, 2026 as the successor to Vertex AI, and said Vertex AI services will ship through it from now on. — [Google Cloud blog: Introducing Gemini Enterprise Agent Platform](https://cloud.google.com/blog/products/ai-machine-learning/introducing-gemini-enterprise-agent-platform); [Campus Technology, May 2026](https://campustechnology.com/articles/2026/05/04/google-intros-new-gemini-enterprise-agent-platform.aspx)

### Inferences
- When a vendor says it will "train Claude on your data" (Claudeに学習させる), it almost certainly means prompting, RAG, Skills or Projects, not changing model weights, because no current Claude model can be fine-tuned by customers on any platform found.
- Gemini fine-tuning exists, but it means a Google Cloud project, a training dataset of input/output examples, and paid tuning and serving. Tuned models are also tied to one base-model version. The Gemini 1.5 Flash-001 retirement shows a tuned model can stop working when its base retires, so it would have to be rebuilt every model generation. Google's main platform has already been renamed once (April 2026).
- For a 20-person company, fine-tuning is the wrong first tool on cost, data-preparation effort and lifecycle risk alike (see Q2).

### Gaps
- I could not read the authoritative AWS page "Supported models and Regions for fine-tuning" ([docs.aws.amazon.com](https://docs.aws.amazon.com/bedrock/latest/userguide/custom-model-supported.html)) because the host was blocked. Whether Bedrock added fine-tuning, distillation or reinforcement fine-tuning for any Claude 4.x/5.x model is unconfirmed by AWS's own page. Every source found says no.
- Google's docs on when tuning is recommended, and tuning/serving prices for tuned Gemini models, could not be read (docs.cloud.google.com blocked).
- No source found on whether Anthropic offers bespoke custom-model training to large enterprises. Nothing self-serve is documented.

---

## Q2. Is fine-tuning even the right tool for "knowing company documents"? What do Anthropic and Google recommend?

### Takeaway
No. The vendors' own guidance points to putting knowledge into the model's context: load everything if it fits (now up to 1M tokens on current Claude models at standard pricing, with prompt caching), or retrieve the relevant parts (RAG, managed File Search, RAG Engine). Recurring procedures and output formats are packaged as Skills or instructions, and live data is reached through tools/MCP. Anthropic's rule of thumb (2024) is to skip RAG entirely when the knowledge base is under about 200k tokens (~500 pages). Google markets RAG Engine and File Search as the way to "ground" Gemini in private data.

### Cited Findings
- Anthropic (Contextual Retrieval post, September 2024, so older than 2025): if a knowledge base is smaller than about 200,000 tokens (roughly 500 pages), you can include the entire knowledge base in the prompt and skip RAG. Larger corpora need a scalable retrieval solution, which the post presents as "contextual retrieval" (contextualized chunks plus embeddings and BM25). — [Anthropic: Introducing Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval) (via search summary)
- Claude 4.6 and later models (except Haiku 5.5) "include the full 1M token context window at standard pricing (A 900k-token request is billed at the same per-token rate as a 9k-token request.)" Claude Haiku 5.5 charges higher rates for prompts over 100,000 tokens. — [Claude docs: Pricing, long context](https://platform.claude.com/docs/en/about-claude/pricing)
- Anthropic describes Agent Skills as "reusable, filesystem-based resources that give Claude domain-specific expertise: workflows, context, and best practices," and says custom Skills "let you package domain expertise and organizational knowledge." — [Claude docs: Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- Anthropic's prompt engineering guide treats prompting as the main lever and notes that some goals such as latency and cost are "more easily" solved "by choosing a different model." The current page has no fine-tuning section. — [Claude docs: Prompt engineering overview](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/overview)
- Google describes RAG Engine, the former "Vertex AI RAG Engine", now part of Gemini Enterprise Agent Platform, as a way to "enrich the LLM context with additional private information" to reduce hallucinations. Vertex AI Search, now called "Agent Search", provides out-of-the-box grounding plus DIY grounding APIs. — [Agent Platform: RAG Engine overview](https://docs.cloud.google.com/gemini-enterprise-agent-platform/build/rag-engine/rag-overview) (via search summary); [Google Cloud: Agent Search](https://cloud.google.com/enterprise-search)
- Google's Gemini API documentation says it "enables Retrieval Augmented Generation ('RAG') through the File Search tool." — [Gemini API: File search](https://ai.google.dev/gemini-api/docs/file-search) (via search summary)

### Inferences
- What fine-tuning is good for, according to general industry practice (not confirmed by a vendor page in this session): consistent style, format or classification behavior learned from many examples. It is a poor fit for factual recall of documents that change, such as price lists that update. Retraining on every price change would be unworkable, and the model cannot cite which document a fact came from.
- A synthesized comparison for a small company with a few hundred documents and defined tasks. Costs and maintenance levels are my judgment, built from the prices in Q3 to Q5:

| Approach | Good for | Rough cost | Maintenance burden | Fit for ~20-person firm |
|---|---|---|---|---|
| Fine-tuning (Gemini on Vertex only; not Claude) | Style, format and classification from many examples | Training plus tuned-model serving; needs an ML-capable vendor | High: rebuild per base-model generation, curate datasets | Poor |
| Long-context "load everything" + prompt caching | Corpus under ~200k tokens (Anthropic's rule of thumb) or up to ~1M on current Claude models; the model sees everything, no retrieval misses | Without caching, the full corpus is billed on every question (expensive); with 1h caching, cheap at low volume | Low: replace files when they change | Good for a few hundred short documents, if they fit |
| RAG (own vector DB, or managed: Gemini File Search, RAG Engine, Claude Projects-style) | Larger or growing corpora; cheaper per question at volume; citations | Indexing about $0.15/1M tokens on Gemini File Search, plus normal tokens per question | Medium: chunking and retrieval quality tuning, re-index on updates; managed tools reduce this | Good, and the default at scale |
| Agent Skills (Claude) | Defined tasks: how to draft an estimate, invoice or reply, with templates, scripts and checklists | ~100 tokens per Skill until triggered; code-execution hours (large free tier) | Low to medium: versioned folders edited by the business | Very good for the "defined business tasks" part |
| Tool use / MCP connectors | Live data: price DB, accounting or CRM system, calendar; writing results back | Tokens plus your own server or connector | Medium: build or host connectors and handle auth | Good when price lists live in a system rather than files |
| Managed agents (Claude Managed Agents, Gemini Enterprise) | Multi-step tasks without hosting your own agent loop | Claude: tokens + $0.08/session-hour; Gemini Enterprise: $21 to $30+/seat/month | Low infrastructure, but beta (Claude) or a per-seat subscription | Optional; worthwhile for automated workflows |

### Gaps
- I could not open a current (2025–2026) official Anthropic page that explicitly compares RAG and fine-tuning. The 200k-token guidance is from 2024 and predates 1M-token context at standard pricing.
- Google's official "when to tune vs. ground" guidance could not be fetched.
- No independent benchmark found comparing answer accuracy of long context vs RAG on Japanese SME documents.

---

## Q3. Anthropic toolset: Agent Skills, Files API, prompt caching, Managed Agents / Agent SDK, MCP. What they offer, status, pricing

### Takeaway
Agent Skills is stable (GA). It suits per-company "how we do things" packages: SKILL.md instructions plus templates and scripts, with pre-built xlsx/docx/pptx/pdf skills for generating estimates and invoices. On the API it runs inside the code-execution sandbox (1,550 free container-hours per org per month, then $0.05/hour). The Files API is out of beta. Prompt caching is GA: reads cost 0.05–0.1x the base input price, writes 1.25x (5-minute TTL) or 2x (1-hour TTL). Managed Agents is beta and costs tokens plus $0.08 per running session-hour. The MCP connector in the Messages API is beta. Most of these features exist on Anthropic-operated platforms but **not** on Amazon Bedrock or Google-managed Vertex AI.

### Cited Findings
**Agent Skills**
- Status "stable". Supported on the Claude API, Claude Platform on AWS, Claude Models on Google Cloud (Anthropic managed), and Microsoft Foundry (hosted-on-Anthropic deployments only). Supported models include Opus 5.5, Sonnet 5.5, Haiku 5.5, Haiku 4.5 and others. — [Claude docs: Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- Skills load in stages ("progressive disclosure"). Metadata is always loaded at about 100 tokens per Skill. Instructions (the SKILL.md body) load only when triggered, at under 5k tokens. Bundled reference files and scripts cost no tokens until read or run, and for scripts only their output enters context. "No practical limit on bundled content." — [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- Pre-built skills: PowerPoint (pptx), Excel (xlsx), Word (docx), PDF. Custom Skills can be created in Claude Code, uploaded through the Skills API (`/v1/skills`), or added in claude.ai settings. — [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- API Skills require the code execution tool. They run in a sandbox with **no network access and no runtime package installation**. Sharing scope on the Claude API is workspace-wide. — [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- In claude.ai, custom Skills are uploaded as zip files and are "available on Pro, Max, Ultra, Team, and Enterprise plans with code execution enabled." — [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- "Custom Skills do not sync across surfaces": claude.ai, the API and Claude Code each need a separate upload. — [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- Skills are **not** covered by Zero Data Retention and are not HIPAA-eligible. Anthropic warns to use Skills only from trusted sources, because a malicious Skill can exfiltrate data. — [Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)

**Code execution pricing (needed for Skills on the API)**
- 1,550 free hours per organization per month, then $0.05 per hour per container, with a minimum of 5 minutes per execution. If files are included in the request, execution time is billed even when the tool is not called. It is free when used together with the newer web search/fetch tools. — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)

**Prompt caching**
- Multipliers: 5-minute cache write 1.25x base input; 1-hour write 2x; cache read 0.1x on most models, **0.05x on Claude Opus 5.5 ($0.20/MTok) and Sonnet 5.5 ($0.10/MTok)**. Caching pays off after one read with the 5-minute TTL, or two reads with the 1-hour TTL. It stacks with the Batch discount (−50%). — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- The minimum cacheable prefix depends on the model, from 512 to 4,096 tokens. Caching is a byte-exact prefix match: any change earlier in the prompt invalidates everything after it. — Anthropic Claude API skill reference bundled with Claude Code (local `shared/prompt-caching.md`, cached Nov 2026); verify at [Claude docs: Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)

**Files API, MCP connector, Managed Agents, Agent SDK, platform availability**
- The Files API and Skills API are out of beta (no beta header). Messages API MCP connector: beta (`mcp-client-2025-11-20`). Managed Agents: beta (`managed-agents-2026-04-01`). — Anthropic Claude API skill reference bundled with Claude Code (local `SKILL.md`, model table cached 2026-11-03); verify at [Files API docs](https://platform.claude.com/docs/en/build-with-claude/files) and [Managed Agents overview](https://platform.claude.com/docs/en/managed-agents/overview)
- Platform availability per that reference: Agent Skills, the Files API, code execution and Managed Agents are available on the Claude API and Claude Platform on AWS but **not on Amazon Bedrock or Vertex AI**. The MCP connector is beta on the Claude API, Claude Platform on AWS and Foundry, and not available on Bedrock or Vertex. Prompt caching, citations and "search results" content blocks (for passing your own RAG results with citations) are available on all platforms. — Anthropic Claude API skill reference (local `shared/platform-availability.md`, cached Nov 2026)
- Managed Agents is "server-managed stateful agents with Anthropic-hosted tool execution": a persisted, versioned agent config, and sessions that each get a container. It supports Skills, MCP, memory stores and scheduled deployments. It is not eligible for Zero Data Retention or HIPAA BAA. — Anthropic Claude API skill reference (local `SKILL.md`)
- Managed Agents pricing: tokens at standard model rates plus **$0.08 per session-hour**, counted only while the session is `running` (idle time is free). This replaces code-execution container billing. Worked example: a 1-hour Opus 5.5 session with 50k input and 15k output tokens costs $0.58. No Batch discount. — [Claude docs: Pricing, Managed Agents](https://platform.claude.com/docs/en/about-claude/pricing)
- The Claude Agent SDK is a separate product: "Claude Code packaged as a library" with built-in file, bash and search tools, MCP and subagents. The customer hosts it. — Anthropic Claude API skill reference (local `SKILL.md`); docs at [code.claude.com Agent SDK](https://code.claude.com/docs/en/agent-sdk)
- Claude Platform on AWS (Anthropic-operated, billed through AWS Marketplace in CCUs at $0.01 each) uses the standard Anthropic prices. — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)

### Inferences
- A practical Claude design for the target company: (1) one Skill per business task, e.g. `estimate-drafting`, `invoice`, `customer-reply`, `procedure-lookup`. Each holds the company's rules, Excel/Word templates and validation scripts, built on the pre-built xlsx/docx skills. (2) Reference documents go into context, either cached in full if the corpus is small or retrieved via RAG; the price list can sit inside the Skill as a file, read only when needed. (3) An MCP or custom tool to a price or customer database if one exists.
- The no-network Skills sandbox on the API means a Skill cannot fetch live prices itself. Live data must come through tools/MCP or be uploaded.
- A company that wants to stay on AWS should note that **Bedrock lacks Skills, Files API, code execution and MCP connector**. "Claude Platform on AWS" (Anthropic-operated, billed through AWS) does have them. That distinction matters when picking a vendor.
- Maintenance burden for Skills is mostly editorial: keep SKILL.md and the templates current, version them, and re-upload them per surface, because Skills do not sync between claude.ai and the API.

### Gaps
- I did not fetch the official Files API, MCP connector or Managed Agents pages directly. Status there comes from Anthropic's bundled API skill reference (cached November 2026), which is authoritative but could lag recent changes.
- Claude app (claude.ai Team/Enterprise) seat prices and the Projects knowledge feature were not researched here. They may be covered by another researcher.

---

## Q4. Gemini equivalents: File Search / grounding, context caching, Gemini Enterprise (formerly Agentspace), Vertex AI Search / RAG Engine, Gems

### Takeaway
Google has three layers. (1) For developers, the Gemini API **File Search tool** is managed RAG launched in November 2025: storage and query-time embeddings are free, indexing costs about $0.15 per 1M tokens, and normal model tokens apply. **Context caching** costs a per-hour storage fee on top of discounted cached reads. (2) For cloud builders, **Gemini Enterprise Agent Platform** (the April 2026 successor to Vertex AI) offers RAG Engine, Agent Search (formerly Vertex AI Search) and supervised tuning. (3) For end users, **Gemini Enterprise** (October 2025, absorbing Agentspace) is a per-seat agent and search workspace, Business edition from about $21 per seat per month. **Gems** in Gemini/Workspace are shareable custom assistants with up to 10 knowledge files.

### Cited Findings
**File Search (Gemini API)**
- Launch post: File Search makes "storage and embedding generation at query time free of charge"; indexing is billed at about **$0.15 per 1M tokens** with `gemini-embedding-001`. — [Google blog: Introducing the File Search Tool in Gemini API](https://blog.google/technology/developers/file-search-gemini-api/) (via search summary; launch-time figure)
- Docs: "you'll only pay for creating embeddings when you first index your files and the normal Gemini model input / output tokens cost." Data imported into a File Search store "is stored indefinitely until you manually delete it", while raw files uploaded through the separate File API are deleted after 48 hours. Text embeddings use gemini-embedding-001; image/multimodal uses gemini-embedding-2; audio and video are not yet supported. — [Gemini API: File search](https://ai.google.dev/gemini-api/docs/file-search) (via search summary)
- A third-party pricing guide says retrieved chunks bill as normal input tokens. — [Puter: Gemini API pricing (Oct 2026)](https://developer.puter.com/tutorials/gemini-api-pricing/)

**Context caching**
- Gemini 3.5 Flash-Lite context caching: **$0.03 per 1M cached tokens plus $1.00 per 1M tokens per hour of storage**. Gemini 3.1 Flash-Lite cached input: $0.025. — [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing) (via search summary)
- Gemini 3.1 Pro Preview on Agent Platform: cached input $0.20 (≤200k prompt) / $0.40 (>200k). The Gemini API page shows $0.10/$0.20 for a "Contributor" tier, an unresolved conflict. — [Google Cloud Agent Platform pricing](https://cloud.google.com/model-garden/pricing) (via search summary)
- Third-party pages report Gemini 3 Flash cache reads at $0.05/1M with storage at $1.00/1M/hour, and Gemini 3.1 Pro storage at $4.50/1M/hour. They disagree on whether only implicit caching (no storage fee) applies to some models. — [TechJack Solutions: Gemini context caching 2026](https://techjacksolutions.com/ai-tools/google-gemini/gemini-context-caching-cost-optimization/)

**Gemini Enterprise Agent Platform (formerly Vertex AI), RAG Engine, Agent Search**
- Announced April 22, 2026 as the successor to Vertex AI. "Vertex AI RAG Engine" is now "RAG Engine", and Vertex AI Search is now "Agent Search". — [Google Cloud blog](https://cloud.google.com/blog/products/ai-machine-learning/introducing-gemini-enterprise-agent-platform); [Agent Search](https://cloud.google.com/enterprise-search); [TechTarget](https://www.techtarget.com/it-infrastructure/news/366642175/Gemini-Enterprise-Agent-Platform-adds-connective-tissue-to-Vertex-AI)

**Gemini Enterprise (end-user product; Agentspace folded in)**
- Launched October 9, 2025, unifying Google's business AI offerings, with Agentspace pages now redirecting to it. Standard and Plus editions "start at $30 per seat per month" on annual plans. — [TechCrunch, Oct 9 2025](https://techcrunch.com/2025/10/09/google-ramps-up-its-ai-in-the-workplace-ambitions-with-gemini-enterprise/); [Axios](https://www.axios.com/2025/10/09/google-gemini-enterprise-subscription)
- Business edition: "starting at $21 USD per seat per month", aimed at small businesses and teams, 1–300 seats, 25 GiB of storage and data indexing per seat (pooled). The annual term is a 12-month commitment billed monthly, at a fixed per-seat price not based on usage. — [Google Cloud: Gemini Enterprise](https://cloud.google.com/gemini-enterprise); [Google support: billing](https://support.google.com/g/answer/16551831) (via search summary)
- Conflicting figure: a UK G-Cloud framework document (January 2026) lists $25 (Business), $35 (Standard) and $60 (Plus) per user per month. This is a procurement baseline, not necessarily list price. — [UK G-Cloud 15 pricing document](https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-15/documents/720213/107330696325999-pricing-document-2026-01-30-0036.pdf)

**Gems (Gemini app / Google Workspace)**
- Custom Gems can take up to 10 uploaded files, including Google Drive references, which always use the latest version of the file. A 2024 update allowed files up to 100 MB each (2024 source, possibly outdated). — [Google Help: Use Gems](https://support.google.com/gemini/answer/15146780); [Workspace Updates, Nov 2024](https://workspaceupdates.googleblog.com/2024/11/upload-google-docs-and-other-file-types-to-gems.html)
- Gem sharing launched for Workspace in September 2025. It is on by default, admins can disable it per domain, organizational unit or group, and it follows Drive sharing settings. Anyone with edit access can change a Gem's instructions and files. Do not share a Gem with knowledge files to anyone who shouldn't see those files. — [Workspace Updates: Gem sharing (Sep 2025)](https://workspaceupdates.googleblog.com/2025/09/gem-sharing-gemini-app-workspace.html); [Google Help: Share a Gem](https://support.google.com/gemini/answer/16504957); [Admin help](https://knowledge.workspace.google.com/admin/gemini/turn-gem-sharing-on-or-off)
- Google promotes Gems with "deeper knowledge and business context" for department-level assistants. — [Google Workspace blog](https://workspace.google.com/blog/product-announcements/new-gemini-gems-deeper-knowledge-and-business-context)

### Inferences
- For a company already on Google Workspace, a shared Gem with up to 10 Drive files (procedures, FAQ, price list) is the lowest-effort way to get a company-specific assistant, with no development. The 10-file limit makes it a fit for a curated subset, not "a few hundred documents" unless they are merged into a few large files.
- For a few hundred documents through an API, Gemini File Search is the closest managed equivalent to "upload and it knows". The indexing cost is trivial (a few hundred documents of ~1–3M tokens costs well under $1 to index), and the vendor handles chunking and embeddings.
- On Gemini, context caching carries a per-hour storage fee. At low volume (~50 questions/day), storing a large cache all day can cost about as much as not caching (see Q5), so File Search or RAG tends to be more economical on Gemini than "load everything" at this scale.
- The renaming churn (Agentspace → Gemini Enterprise; Vertex AI → Gemini Enterprise Agent Platform; Vertex AI Search → Agent Search) is itself a maintenance risk for vendor documentation and integrations.

### Gaps
- The current File Search indexing price on the official pricing page and any per-store limits could not be confirmed (ai.google.dev blocked). $0.15/1M is the launch figure.
- RAG Engine and Agent Search pricing were not found.
- Which Gemini Enterprise edition includes which connectors (e.g., Microsoft 365, Box) was not researched.

---

## Q5. Model prices per million tokens and a rough monthly API cost for a 20-person company (~50 questions/day over a few hundred documents)

### Takeaway
With RAG at about 10k input and 2k output tokens per question, ~1,100 questions per month costs roughly **$2 (Claude Haiku 5.5) to $90 (Claude Opus 5.5)**, about **$44 on Claude Sonnet 5.5** and about **$33 on Gemini 3.6 Flash**. Loading a whole 300k-token corpus on every question is affordable **only with prompt caching** (Sonnet 5.5 about $80/month cached vs. about $680 uncached). At 50 questions per person per day (~22,000/month), RAG on a mid-tier model costs about $660–$900/month, and model choice matters more than the knowledge technique.

### Cited Findings
**Claude (Anthropic first-party, USD per million tokens: input / output; cache read)** — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- Claude Opus 5.5: $4 / $20; 5-minute write $5, 1-hour write $8, cache read $0.20.
- Claude Sonnet 5.5: $2 / $10; 5-minute write $2.50, 1-hour write $4, cache read $0.10.
- Claude Haiku 5.5: $0.10 / $0.50 for prompts up to 100k tokens (cache read $0.01, 1-hour write $0.20); $0.50 / $2.50 above 100k tokens (cache read $0.05, 1-hour write $1).
- Claude Fable 5.2 (top tier): $8 / $40. Previous generation: Sonnet 4.6 $3/$15, Haiku 4.5 $1/$5, Opus 4.x $5/$25.
- Batch API: −50% on input and output. US-only inference (`inference_geo: "us"`) adds a 1.1x multiplier. Bedrock and Google-managed Vertex set their own prices; their regional endpoints carry a 10% premium over global.
- Claude 4.7 and later models use a newer tokenizer that "produces approximately 30% more tokens for the same text."
- The current models (Opus 5.5, Sonnet 5.5, Haiku 5.5) run adaptive thinking that cannot be turned off on Opus 5.5. Thinking is billed as output whether or not it is shown. — Anthropic Claude API skill reference (local `SKILL.md`, cached 2026-11-03)
- Web search on the Claude API costs $10 per 1,000 searches. — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)

**Gemini (paid tier, USD per million tokens)**
- Gemini 3.6 Flash: $1.50 input / $7.50 output. Google contrasts it with 3.5 Flash's $9.00 output. — [Gemini API: What's new in Gemini 3.6 Flash](https://ai.google.dev/gemini-api/docs/whats-new-gemini-3.6) (via search summary); [Google blog: Gemini 3.6 Flash, 3.5 Flash-Lite](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-3-6-flash-3-5-flash-lite-3-5-flash-cyber/)
- Gemini 3.5 Flash: $1.50 input / $9.00 output, with output including reasoning tokens, on the global endpoint. Non-global input costs $1.65 and batch input $0.75. — [Google Cloud Agent Platform pricing](https://cloud.google.com/model-garden/pricing) (via search summary). Developers complained it cost "3x the price" of Gemini 3 Flash. — [Google AI dev forum](https://discuss.ai.google.dev/t/gemini-3-5-flash-is-not-an-upgrade-its-a-reasoning-lobotomy-at-3x-the-price/147155)
- Gemini 3.5 Flash-Lite: $0.30 / $2.50, cached $0.03, storage $1.00/1M/hour; non-global Vertex $0.33 / $2.75. — [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing); [Google blog](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-3-6-flash-3-5-flash-lite-3-5-flash-cyber/) (via search summary)
- Gemini 3.1 Pro (Preview): $2 / $12 for prompts ≤200k tokens; $4 / $18 above 200k. — [Gemini 3 developer guide](https://ai.google.dev/gemini-api/docs/gemini-3); [Agent Platform pricing](https://cloud.google.com/model-garden/pricing) (via search summary)
- Gemini 3.1 Flash-Lite: $0.25 / $1.50, cached $0.025. Gemini 3 Flash: $0.50 / $3.00. — [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing) (via search summary); [TokenMix blog](https://tokenmix.ai/blog/gemini-api-pricing)
- Conflict: one third-party November 2026 table lists "Gemini 3.6 and 3.8 Flash" at an introductory $0.75 / $3.75 through December 31, 2026, rising to $1.50 / $7.50 from January 1, 2027. This is unconfirmed against Google. — [BenchLM: Gemini API pricing (Nov 2026)](https://benchlm.ai/google/api-pricing)
- Gemini File Search indexing costs about $0.15 per 1M tokens; storage and query-time embeddings are free. — [Google blog: File Search](https://blog.google/technology/developers/file-search-gemini-api/)

### Inferences
These are my calculations from the prices above. Assumptions: 50 questions per day company-wide × 22 working days = **1,100 questions/month**. The high case is 50 per person per day = ~22,000/month. Corpus: "a few hundred documents" ≈ **300k tokens**, an assumption; Japanese token counts are uncertain, and Claude's newer tokenizer adds about 30%.

**Pattern A: RAG / File Search.** Per question: ~10,000 input tokens (instructions + retrieved passages + question) and ~2,000 output tokens (answer or draft, including thinking).

| Model | $/question | ~1,100 q/month | ~22,000 q/month |
|---|---|---|---|
| Claude Opus 5.5 | $0.080 | ~$88 | ~$1,760 |
| Claude Sonnet 5.5 | $0.040 | ~$44 | ~$880 |
| Claude Haiku 5.5 | $0.002 | ~$2 | ~$44 |
| Gemini 3.1 Pro | $0.044 | ~$48 | ~$970 |
| Gemini 3.6 Flash | $0.030 | ~$33 | ~$660 |
| Gemini 3.5 Flash-Lite | $0.008 | ~$9 | ~$176 |

Indexing 300 documents (~1–3M tokens) on Gemini File Search: about $0.15–$0.45 one-time, plus re-indexing when documents change.

**Pattern B: load all 300k tokens on every question.** Low case (1,100 questions/month). The cached variant uses a 1-hour TTL kept warm by ~6 questions/hour through the working day, so about one write per day.
- Claude Sonnet 5.5, **cached**: write 0.3M×$4 = $1.20/day, plus 50 reads × 0.3M×$0.10 = $1.50, plus output 50×2k×$10/M = $1.00, ≈ $3.70/day ≈ **$81/month**. **Uncached**: 50 × 0.3M × $2 = $30/day plus output ≈ **$680/month**.
- Claude Opus 5.5, cached: about $7.40/day ≈ **$163/month**; uncached ≈ **$1,360/month**.
- Claude Haiku 5.5 (over-100k prompt rates), cached: about $1.30/day ≈ **$29/month**.
- Gemini 3.5 Flash-Lite with explicit caching: storage 0.3M × $1/M/hour × 10 hours = $3/day, plus reads 50×0.3M×$0.03 = $0.45, plus output ≈ $3.8/day ≈ **$84/month**. Uncached ≈ $105/month. The storage fee eats most of the saving at this volume.
- At the high case (22,000/month), cached long context on Sonnet 5.5 costs ≈ $1,100/month vs ≈ $880 with RAG, so RAG becomes cheaper as volume grows.

**Overheads:**
- Agent Skills on the API: 1,100 runs × 5-minute minimum ≈ 92 container-hours/month, well inside the 1,550 free hours, so ~$0 extra. At 22,000 runs (≈1,833 hours) the overage is ≈ 283 h × $0.05 ≈ $14/month.
- Managed Agents: 1,100 sessions × ~2 running minutes ≈ 37 hours × $0.08 ≈ $3/month on top of tokens.

**Takeaways from these numbers:**
- API token cost is small relative to a 20-person company's budget in every sensible configuration (roughly $2–$200/month at the low case). The real costs are integration, document preparation and maintenance: vendor or staff time.
- For comparison, per-seat products put 20 seats of Gemini Enterprise Business at ~$420/month (at $21/seat) and Standard at ~$600/month. A custom API build is cheaper to run but costs more to build.

### Gaps
- Actual token counts for the company's Japanese documents are unknown. The 300k-token corpus and 10k/2k per-question figures are assumptions. Price lists and past estimates in Excel or PDF may tokenize very differently.
- Official per-hour context-cache storage prices for Gemini 3.6 Flash and 3.1 Pro on the standard tier could not be confirmed.
- Bedrock and Google-managed Vertex prices for Claude were not collected (partner-set; Vertex pages blocked).
- Thinking-token volume per question on current models was not measured. Output could be well above 2k tokens at higher effort settings.

---

## Q6. Japanese-language quality considerations

### Takeaway
Anthropic publishes per-language figures: on Global-MMLU, current Claude models score **97.4–99.5% of their own English score in Japanese** (Opus 5.5 99.2%, Sonnet 5.5 98.4%, Haiku 5.5 97.4%, Fable 5.2 99.5%). The cheapest tier drops the most. I found no equivalent official per-language table for Gemini in this session.

### Cited Findings
- Global-MMLU zero-shot scores, as a percentage of the same model's English score: **Japanese: Claude Fable 5.2 99.5%, Opus 5.5 99.2%, Sonnet 5.5 98.4%, Haiku 5.5 97.4%.** Measured with adaptive thinking at `max` effort. Anthropic says to "compare languages within a model, not to rank models," and calls differences under ~1 point noise. — [Claude docs: Multilingual support](https://platform.claude.com/docs/en/build-with-claude/multilingual-support)
- Anthropic's best practices: state the response language explicitly in the system prompt; prompt for "idiomatic speech as if it were a native speaker" for fluency; submit text in its native script; consider cultural context. — [Claude docs: Multilingual support](https://platform.claude.com/docs/en/build-with-claude/multilingual-support)
- Claude 4.7 and later models use a tokenizer that yields about 30% more tokens for the same text, which affects cost estimates for any language. The page gives no Japanese-specific figure. — [Claude docs: Pricing](https://platform.claude.com/docs/en/about-claude/pricing)

### Inferences
- Japanese quality is unlikely to be the deciding factor between Claude tiers or between Claude and Gemini for business drafting. The bigger risks are domain terms (product names, industry jargon, 敬語 conventions in customer replies) and number accuracy in estimates and invoices. Skills with templates and examples, plus deterministic scripts for calculations (e.g., tax and totals in an xlsx Skill), address those better than any model choice.
- Because Global-MMLU measures knowledge Q&A, not business writing or 敬語, a small evaluation on the company's own real past estimates and replies is the right test.

### Gaps
- No official Google per-language benchmark for Gemini 3.x in Japanese was found. The relevant pages could not be fetched.
- No Japanese-specific tokenization ratio (characters per token) was found for current Claude or Gemini models, so the Japanese token counts in the cost model are unverified.
- No independent Japanese business-writing benchmark (e.g., keigo quality, estimate accuracy) comparing Claude and Gemini was found.
