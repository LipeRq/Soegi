# Data handling, privacy and security for a vendor-built "in-house AI" (社内AI) that sends Japanese SME documents to the Claude API or Gemini API (as of Nov 2026)

Research method note: this session's network blocked direct fetches of privacy.claude.com and ai.google.dev, so most findings below come from web-search results that point at the named primary pages (Anthropic privacy center / platform docs, Google AI and Google Cloud docs, AWS docs, ppc.go.jp). Each claim links to the page the search surfaced. Where a search summary relied on secondary sites, or sources conflict, this is marked **[secondary]** or **[conflict]**. Before quoting anything in a contract or sales document, re-read the primary page.

## Q1. Anthropic: training use, default retention, ZDR, Bedrock/Vertex, data residency, and 2025–2026 policy changes

### Takeaway
Under Anthropic's commercial terms (API, Claude Platform, Team/Enterprise), customer content is not used for training by default. Standard API retention is shown as "within 30 days" on the current official page, but third parties report it was cut to 7 days in Sept 2025, so that point is a conflict to re-check. Zero Data Retention (ZDR) needs a contract with sales, and some features are excluded. The 2026 "Covered Models" policy requires 30-day retention for the newest models, even for ZDR customers. The first-party API offers no Japan-only processing; Amazon Bedrock's Japan cross-Region inference profile (Tokyo and Osaka) is the documented route to keep Claude inference inside Japan.

### Cited Findings
**Training use (commercial vs consumer)**
- Anthropic's API docs say retained API data is "never used for model training without your express permission." — [API and data retention – Claude Platform Docs](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)
- Anthropic's legal-work guidance says: "under our commercial terms, by default, customer content from Team and Enterprise plans, the Claude Platform, and the API is not used to train our models." — [Using Claude for Legal Work (support.claude.com)](https://support.claude.com/en/articles/15707726-using-claude-for-legal-work-privilege-confidentiality-and-how-to-think-about-configuration)
- In 2025 Anthropic changed its **consumer** terms (Claude Free/Pro/Max) so that consumer chats can be used for training if the user allows it, with longer retention for users who opt in. This change does not cover commercial or API use. This is the main source of "Claude now trains on your data" headlines that SMEs may have seen. — [Updates to Consumer Terms and Privacy Policy (Anthropic, Aug 2025)](https://www.anthropic.com/news/updates-to-our-consumer-terms) (this page appeared in search but could not be fetched here; the scope detail is from that announcement and should be re-checked)

**Default retention [conflict]**
- The official privacy-center page, as surfaced by search in Nov 2026, says Anthropic "automatically delete[s] inputs and outputs on our backend within 30 days of receipt or generation." Exceptions cover longer retention under customer control, agreed arrangements, Usage Policy enforcement, and legal requirements. — [How long do you store my organization's data? (privacy.claude.com)](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
- Several third-party sites say standard API log retention was cut from 30 days to 7 days around 14–15 Sept 2025. — [TIAMAT on DEV Community [secondary]](https://dev.to/tiamatenity/llm-api-telemetry-catastrophe-what-claude-chatgpt-groq-really-log-about-you-22p3); [Velus comparison [secondary]](https://www.velus.app/blog/data-retention-policies-compared)
- One secondary post says the policy "moved the other way" about nine months later (around mid-2026), which would fit the current page saying 30 days. — [moviwa.ai [secondary, unverified]](https://moviwa.ai/en/blog/eliminar-chat-no-elimina-nada)
- Another aggregator says Anthropic does not publish a specific API retention window, which contradicts both figures. — [TheRouter.ai [secondary]](https://therouter.ai/blog/llm-api-privacy-data-retention-cross-provider-reference/)

**Zero Data Retention (ZDR)**
- Under ZDR, Anthropic does not store prompts or responses at rest after the API response is returned. ZDR is enabled per organization by the account team (contact sales) and does not automatically extend to other organizations under the same account. Some features, such as the Files API and batch processing, are not ZDR-eligible, and consumer products are excluded. — [API and data retention – Claude Platform Docs](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)
- A ZDR organization can turn data retention back on for a single Workspace, for example to use features that need retention. — [Turn on data retention for a Workspace in a ZDR organization (support.claude.com)](https://support.claude.com/en/articles/16824617-turn-on-data-retention-for-a-workspace-in-a-zero-data-retention-organization)

**2026 change: "Covered Models" require 30-day retention**
- Anthropic's official page says prompts sent to, and outputs from, "Covered Models" are kept for 30 days to support safety work. Legacy ZDR is not available for them unless Anthropic expressly authorizes it. By default no Anthropic staff can read the retained conversations; review happens through a controlled path, for example when automated trust-and-safety systems flag content. — [Data retention practices for Covered Models (support.claude.com)](https://support.claude.com/en/articles/15425996-data-retention-practices-for-covered-models); same article on [privacy.claude.com](https://privacy.claude.com/en/articles/15425996-data-retention-practices-for-covered-models)
- Secondary sources say the policy took effect on **9 June 2026**. The first Covered Models were "Claude Mythos 5" and "Claude Fable 5", with "5.1" versions added around 31 Aug 2026. Sources disagree on whether the 30-day rule also applies on Bedrock, Vertex and Microsoft Foundry. — [IntuitionLabs [secondary]](https://intuitionlabs.ai/insights/guides/zero-data-retention-claude-anthropic-life-sciences); [Brinvik [secondary]](https://brinvik.com/en/journal/claude-zero-data-retention-covered-models); [developersdigest [secondary]](https://www.developersdigest.tech/models/data-retention/anthropic)

**Data residency, first-party API**
- Anthropic's `inference_geo` parameter can be set per request or as a Workspace default. It is available on the first-party API, Claude Platform on AWS, and Claude Models on Google Cloud. The documented values are `us` (inference stays in US data centers, at 1.1x price) and `global`. **No Japan option is documented.** — [Data residency – Claude Platform Docs](https://platform.claude.com/docs/en/manage-claude/data-residency); [Claude Platform on AWS – Claude Platform Docs](https://platform.claude.com/docs/en/build-with-claude/claude-platform-on-aws)
- Third-party sources say first-party API and Enterprise data is stored in the US, and that a Workspace's storage geo supports only `us` and cannot be changed after creation. — [Lingaro [secondary]](https://lingarogroup.com/insights/claude-data-residency-and-compliance-explained); [Harmonic Security handbook [secondary]](https://handbook.harmonic.security/handbook/4.-data-protection-and-residency/4.3-data-residency-and-regional-inference)
- One blog (Versaroc) claims "Japan-Standard" Anthropic endpoints in Tokyo and Osaka. The claim is internally inconsistent and unofficial, so **do not rely on it**. — [Versaroc [unreliable]](https://www.versaroc.co.jp/en/blog/claude-4-5-japan-data-residency-agent-governance-2026-1786590173032)

**Claude on Amazon Bedrock**
- Bedrock's **Japan cross-Region inference (CRIS)** profile launched for Claude Sonnet 4.5 and Haiku 4.5 (around 30 Sept to Oct 2025). AWS says requests stay within Japan for the whole inference lifecycle, routed between Tokyo (ap-northeast-1) and Osaka (ap-northeast-3). Profile IDs carry a `jp.` prefix (for example `jp.anthropic.claude-haiku-4-5-20251001-v1:0`). Bedrock also offers Global CRIS, which can route to any supported commercial Region worldwide. — [AWS ML Blog: Bedrock CRIS for Claude Sonnet 4.5 and Haiku 4.5 in Japan and Australia](https://aws.amazon.com/blogs/machine-learning/introducing-amazon-bedrock-cross-region-inference-for-claude-sonnet-4-5-and-haiku-4-5-in-japan-and-australia); [AWS Japan blog: Japan CRIS](https://aws.amazon.com/jp/blogs/news/amazon-bedrock-now-supports-japan-cross-region-inference); [AWS docs: inference profile support](https://docs.aws.amazon.com/jp_jp/bedrock/latest/userguide/inference-profiles-support.html)
- Japanese developer write-ups report `jp.` profiles for later Claude models (for example `jp.anthropic.claude-opus-4-7`) and a guide to running Claude Code via Bedrock in domestic regions. These are not AWS-official, so check the current model list. — [Zenn [secondary]](https://zenn.dev/nemutaizo/articles/afe031ef2310ea?locale=en); [Classmethod: Claude Code on Bedrock in Japan regions [secondary]](https://dev.classmethod.jp/en/articles/claude-code-bedrock-jp-region/); [Classmethod: Bedrock in Osaka region](https://dev.classmethod.jp/articles/amazon-bedrock-supports-osaka-region/)
- AWS says Bedrock does not share customer inputs or outputs with third-party model providers (so Anthropic does not receive them) and does not use them to train or improve base models. Fine-tuning works on a private copy of the model. — [AWS Bedrock Security & Compliance](https://aws.amazon.com/bedrock/security-compliance/)
- Bedrock now documents **data retention modes** that can be set per Region. Some modes let AWS keep data for safety or human review, but never pass it to the provider. Under the "none" mode, no request or response data is written to durable storage. The same page notes that setting `store=false` alone does not guarantee zero retention. — [Data retention – Amazon Bedrock User Guide](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html)

**Claude on Google Vertex AI**
- Google Cloud offers multi-region Claude endpoints on Vertex AI for the **US and EU only**. — [Google Cloud blog: Multi-region endpoints for Claude on Vertex AI](https://cloud.google.com/blog/products/ai-machine-learning/multi-region-endpoints-for-claude-available-on-vertex-ai)
- Google's Gemini Enterprise data-residency table lists a Claude model (Sonnet 5.5) as "Not available" in in-country regions, including JP. That table covers the Gemini Enterprise product, not raw Vertex Model Garden. — [Data residency for Gemini Enterprise (docs.cloud.google.com)](https://docs.cloud.google.com/gemini/enterprise/docs/locations)

### Inferences
- For a vendor whose SME clients ask whether data stays in Japan, **Claude via Bedrock with a `jp.` inference profile** is the clearest documented answer as of late 2025–2026. The first-party Anthropic API currently means US or global processing and US storage. Claude on Vertex AI has no documented Tokyo or Osaka option in the sources found.
- Bedrock adds a contractual layer that SMEs find reassuring: the model provider never receives the data, and AWS is a familiar cloud vendor in Japan. Both points come from AWS's own statements.
- "No training" holds on every commercial Anthropic channel (API, Bedrock, Vertex). The 2025 consumer-terms change does not affect a properly built vendor system. Vendors should still explain this, because SMEs may have seen the consumer headlines.
- "We use ZDR" now needs care. The newest Covered Models carry a mandatory 30-day retention, so a vendor promising zero retention must either use non-covered models or disclose the 30-day safety retention.

### Gaps
- Could not fetch privacy.claude.com directly, so the current official API retention period (30 days vs 7 days) and the date of any reversal were not confirmed. **Re-verify before quoting.**
- Exact list of Covered Models and whether the 30-day rule applies on Bedrock and Vertex: only secondary sources found.
- Retention periods for Usage-Policy-flagged content and for feedback were not confirmed in this session.
- Not confirmed: whether Claude on Vertex AI is available in asia-northeast1 or asia-northeast2 as a regional endpoint.
- Not confirmed: which legal entity Japanese customers contract with for Bedrock (AWS Japan G.K. or AWS overseas). This matters for the APPI "foreign third party" analysis in Q3.

## Q2. Google: Gemini API free vs paid, Vertex AI data governance and ZDR, Japan regions, Gemini for Workspace

### Takeaway
On the Gemini Developer API (AI Studio), **free (unpaid) usage may be used to improve Google products and read by human reviewers**. Paid usage is not used for product improvement, unless the customer opts into the "Contributor" tier or shares logs or datasets. Vertex AI (now documented as "Gemini Enterprise Agent Platform") is the enterprise route. Request-response logging is off by default, ZDR is possible, and Gemini models can run in Tokyo (asia-northeast1) with in-region ML processing. Gemini for Workspace states it does not use customer data for training without permission.

### Cited Findings
**Gemini Developer API (ai.google.dev): unpaid vs paid**
- The Gemini API Additional Terms say that for **Unpaid Services**, human reviewers may read, annotate and process inputs and outputs to improve quality and products. Google says it disconnects the data from the Google Account, API key and Cloud project before reviewers see it, and advises users not to submit sensitive or personal information to unpaid services. — [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms)
- For **Paid Services** (including paid Gemini API quota), Google does not use prompts or responses to improve its products. Billing decides which terms apply: usage counts as paid when you are charged for it. — [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms)
- The pricing page lists a "Used to improve our products" flag per model and tier. Paid tiers generally show "No". A **Contributor tier** shows "Yes" even though it is paid. Free tiers mostly show "Yes". — [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing)
- By default, prompts and responses in logs are not used for product improvement. **Sharing a dataset or enabling the Contributor tier opts that data into the unpaid-services terms.** — [Data logging and sharing – Gemini API docs](https://ai.google.dev/gemini-api/docs/logs-policy)
- Developer forum threads show confusion about when free tier ends and paid terms start after enabling billing, and at least one user asked to delete sensitive personal data submitted on the free tier. — [Google AI Developers Forum: free vs paid after billing [secondary]](https://discuss.ai.google.dev/t/clarification-on-gemini-api-free-tier-vs-paid-tier-after-billing-activation/96995); [Forum: deletion request for free-tier data [secondary]](https://discuss.ai.google.dev/t/request-for-data-deletion-sensitive-personal-information-processed-via-google-ai-studio-free-tier/107390)

**Vertex AI / Gemini Enterprise Agent Platform**
- Google Cloud docs now use the name "Gemini Enterprise Agent Platform" for Vertex AI generative AI. — [Gemini Enterprise Agent Platform and zero data retention](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/vertex-ai-zero-data-retention)
- ZDR mechanics:
  - Request-response logging is off by default, and turning it on breaks zero retention.
  - For the Interactions API, `store` defaults to `true` and must be set to `false` explicitly.
  - In-memory caching of inputs and outputs is on by default with a 24-hour TTL; Google says it does not break ZDR.
  
  — [Vertex AI zero data retention](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/vertex-ai-zero-data-retention); [Vertex AI data governance](https://cloud.google.com/vertex-ai/generative-ai/docs/data-governance?authuser=2)
- Google's generative AI security controls (for example VPC-SC and CMEK) are documented per feature. — [Security controls for Generative AI](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/security-controls)
- **Japan regions:** Tokyo (asia-northeast1) is a Vertex location. A June 2026 release note reportedly says a new Gemini Flash model is GA in asia-northeast1, and that in Japan both regions support regional endpoints, in-region ML processing for data residency, and Provisioned Throughput. The search summary named the model "Gemini 3.8 Flash"; verify the name. — [Vertex locations](https://docs.cloud.google.com/vertex-ai/docs/general/locations); [Gemini Enterprise Agent Platform release notes](https://docs.cloud.google.com/gemini-enterprise-agent-platform/release-notes)
- **[conflict]** The Gemini 2.5 Pro model page lists asia-northeast1 as a supported region. The Gemini Enterprise data-residency table says the JP in-country region does not offer 2.5 Pro and that in-country regions (CA, IN, JP, SG, UK) lack at-rest data residency for that model. The two pages cover different products. — [Gemini 2.5 Pro model page](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/2-5-pro); [Gemini Enterprise data residency](https://docs.cloud.google.com/gemini/enterprise/docs/locations)
- Google Cloud's "training restriction" (no training on customer data without permission) is described in the data governance docs and the Cloud Service Specific Terms, but this session only found it via a secondary blog. — [Revolgy [secondary]](https://www.revolgy.com/insights/blog/how-google-workspace-keeps-your-data-safe-when-using-generative-ai)

**Gemini for Google Workspace**
- Google says Workspace data used with Gemini is not used to train or improve Gemini models, or for ad targeting, without permission. — [Google Workspace: Generative AI Security, Compliance and Privacy](https://workspace.google.com/security/ai-privacy/); [Google Workspace AI Tools for Business](https://workspace.google.com/solutions/ai/)
- The Gemini-in-Workspace help page says the protections apply to work and school accounts. Personal accounts that share data with Gemini Apps may have it used for training and improvement. — [Learn how Gemini in Gmail, Docs, ... protects your data (Google Help)](https://support.google.com/meet/answer/14615114?hl=en); [Use Gemini Apps with a work or school Google Account](https://support.google.com/gemini/answer/14620100?hl=en&co=DASHER._Family%3DBusiness-Enterprise)

### Inferences
- **The biggest practical risk on the Google side is a vendor (or an SME employee) using a free AI Studio key.** Free-tier data may be reviewed by humans and used for product improvement, which conflicts directly with the PPC's 2023 warning (Q3). Vendors should contractually commit to **paid tier only, Contributor tier off, and no dataset sharing**, or use Vertex AI.
- For a "processed in Japan" promise with Gemini, **Vertex AI in asia-northeast1 (or asia-northeast2) with regional endpoints** is the documented path. The Gemini Developer API does not appear to offer region selection (not confirmed; see Gaps).
- Workspace customers on business editions already have a no-training commitment. A vendor competing with Gemini for Workspace therefore cannot sell "no training" as a unique benefit. It is the minimum buyers expect.

### Gaps
- ai.google.dev could not be fetched, so the exact terms wording, the paid-tier abuse-monitoring retention period, and any EEA/UK/CH-specific rule were not confirmed.
- No source confirmed whether the Gemini Developer API offers data residency or region pinning.
- The Vertex "training restriction" wording was not confirmed from a primary Google page.

## Q3. Japanese rules and guidance: APPI (委託 / 外国にある第三者への提供), PPC generative-AI notices, AI事業者ガイドライン, IPA and SME templates, AI推進法

### Takeaway
The PPC's 2 June 2023 注意喚起 remains the core APPI reference for generative AI. Personal data in prompts must stay within the 利用目的. If personal data entered without consent is handled for purposes other than producing the response, that may violate APPI, so the business must check that the provider does not use it for machine learning. Sending personal data to a US provider (Anthropic or Google) triggers Article 28 (外国にある第三者への提供) unless the provider is judged not to "handle" (取り扱わない) the data under the cloud exception. Law firms disagree on whether an LLM API qualifies for that exception. Soft-law guidance (AI事業者ガイドライン v1.2, March 2026; IPA guidelines; Tokyo and JDLA templates) supplies the checklists SMEs and vendors use. The AI推進法 (in force 1 Sept 2025) imposes no penalties on businesses.

### Cited Findings
**PPC 注意喚起 (2 June 2023)**
- The PPC published 「生成AIサービスの利用に関する注意喚起等について」 with points for businesses, government bodies and general users, plus a leaflet. — [個人情報保護委員会 報道発表 令和5年6月2日](https://www.ppc.go.jp/news/press/2023/230602kouhou/); [ScanNetSecurity](https://scan.netsecurity.ne.jp/article/2023/06/13/49506.html); [窓の杜](https://forest.watch.impress.co.jp/docs/news/1506389.html)
- What it asks of businesses (個人情報取扱事業者):
  1. When entering personal information in prompts, confirm the use stays within the specified 利用目的.
  2. Entering personal data without the person's consent, where the provider then handles it for purposes other than producing the response, **may violate APPI**.
  3. So the business should confirm the provider does **not use the data for machine learning**.
  
  — [PPC 230602kouhou](https://www.ppc.go.jp/news/press/2023/230602kouhou/)
- At the same time, the PPC gave OpenAI administrative guidance, including not collecting 要配慮個人情報 (sensitive personal information) without prior consent. — [Impress Watch](https://www.watch.impress.co.jp/docs/news/1505816.html); [Cabinet Office AI strategy council material (PPC)](https://www8.cao.go.jp/cstp/ai/ai_senryaku/3kai/kojinjouhou.pdf)

**APPI: cloud exception, 委託, and Article 28**
- **Cloud exception (Q&A 7-53 lineage):** whether storing data with a cloud provider counts as "提供" depends on whether the provider is set up to *handle* the personal data, not on whether the stored data contains it. — [STORIA法律事務所 (explaining PPC Q&A)](https://storialaw.jp/blog/10005)
- Even when servers are in Japan, a foreign-operated cloud that handles the stored data counts as a 外国にある第三者 (foreign third party). If it does not handle the data, it does not. — [PPC FAQ 1-12-4](https://www.ppc.go.jp/all_faq_index/faq1-q12-4/)
- "Does not handle" is generally taken to mean the contract or terms say so and access controls are in place. — [mamoru-kun解説 [secondary]](https://www.mamoru-kun.com/tips/cm-personal-information-protection-cloudserver-socialplugin/)
- Whether a party is "foreign" is judged by the business's location (for example its registered seat), not the server's location. — [GVA法律事務所](https://gvalaw.jp/blog/i20211202/)
- **Legal views differ for LLMs.** One law firm says a provider's explicit "no machine learning" promise does not necessarily mean it "does not handle" the data, so the input may still count as third-party provision. — [松田法律事務所 2024-1-1](https://jmatsuda-law.com/legal-note/2024-1-1/)
- A 2026 article stresses that relying on the cloud exception does not remove the business's own 安全管理措置 (security-control) duties. — [Business & Law 2026-04-09](https://businessandlaw.jp/articles/a20260409-1/)
- Even under the cloud exception, the business must apply 安全管理措置, including 外的環境の把握: understanding the foreign country's privacy regime. — [PPC FAQ 5-16-4](https://www.ppc.go.jp/all_faq_index/faq5-q16-4/)
- **Article 28 has three routes for providing personal data to a foreign third party:**
  1. Prior consent from the person, with information given in advance about the foreign country's regime and the recipient's safeguards.
  2. The recipient is in a country with equivalent protection.
  3. The recipient has a **基準適合体制** (a set-up meeting the standard). For example, a Japanese business **entrusting (委託)** data handling to a foreign company can establish this **through a contract between the two parties**. In that case Art. 28(3) requires continuing measures to ensure the 相当措置 (equivalent safeguards), plus information to the person on request.
  
  — [PPC ガイドライン(外国にある第三者への提供編)](https://www.ppc.go.jp/personalinfo/legal/guidelines_offshore/); [ガイドラインPDF (2023-12-27 version)](https://www.ppc.go.jp/files/pdf/231227_guidelines02.pdf)
- When relying on 基準適合体制, the PPC FAQ says to check at the time of provision whether foreign laws could affect the safeguards, then review the recipient's implementation regularly (for example about once a year). — [PPC FAQ 2-5-10](https://www.ppc.go.jp/all_faq_index/faq2-q5-10/)
- Removing names so the data is not personal information for the foreign recipient is covered by a separate PPC FAQ on whether consent is still needed. — [PPC FAQ 1-12-8](https://www.ppc.go.jp/all_faq_index/faq1-q12-8/)

**AI事業者ガイドライン (総務省・経産省)**
- Version history: v1.0 April 2024, v1.1 March 2025, **v1.2 published 31 March 2026**. v1.2 adds material on AI agents and physical AI. It is non-binding soft law with no penalties, but is increasingly used as the reference when business partners check a company's AI governance. As of Oct 2026, further revisions (including trimming the 「はじめに」 introduction and more on agents) were under discussion. — [PwC Japan AI guideline column](https://www.pwc.com/jp/ja/knowledge/column/ai-governance/ai-guideline-03.html); [総務省 資料](https://www.soumu.go.jp/main_content/001099499.pdf) (the version dates come from the search summary of these soumu.go.jp and PwC results; confirm on METI's AI事業者ガイドライン page)

**AI推進法 and the AI Basic Plan**
- 人工知能関連技術の研究開発及び活用の推進に関する法律 (the AI Promotion Act) was enacted in May 2025 and fully in force from **1 Sept 2025**. It defines business responsibilities but sets no penalties. — [AI総研 解説 [secondary]](https://www.ai-souken.com/article/what-is-ai-promotion-law); [内閣府 AI戦略](https://www8.cao.go.jp/cstp/ai/index.html)
- The first 人工知能基本計画 (AI Basic Plan) was approved by cabinet on 23 Dec 2025, and a second-phase plan on 14 July 2026. — [内閣府 プレス 2026-02-06](https://www.cao.go.jp/press/new_wave/20260206.html); [ai-government-portal [secondary]](https://ai-government-portal.com/%E7%AC%AC%E2%85%B1%E6%9C%9Fai%E5%9F%BA%E6%9C%AC%E8%A8%88%E7%94%BB%EF%BC%882026%E5%B9%B47%E6%9C%88%E9%96%A3%E8%AD%B0%E6%B1%BA%E5%AE%9A%EF%BC%89%E3%81%AE%E8%A6%81%E7%82%B9%E3%81%A8%E7%89%B9%E5%88%A5/)

**IPA and SME templates**
- IPA 「テキスト生成AIの導入・運用ガイドライン」 (July 2024):
  - Purpose: reduce organizations' unease and support safe adoption.
  - Structure: chapters for the person introducing the tool, the person operating it (writing usage rules), and security staff (risk management).
  - RAG: when RAG data includes confidential or personal information, **access restrictions and regular data inventory** matter.
  
  — [IPA ページ](https://www.ipa.go.jp/jinzai/ics/core_human_resource/final_project/2024/generative-ai-guideline.html); [PDF](https://www.ipa.go.jp/jinzai/ics/core_human_resource/final_project/2024/f55m8k0000003spo-att/f55m8k0000003svn.pdf)
- IPA 「中小企業の情報セキュリティ対策ガイドライン 第4.0版」 includes a section on generative AI and cybersecurity. An explainer dates it 27 March 2026. SME-oriented summaries stress an **allowlist of approved AI services** and **human review of outputs before use**. — [IPA PDF v4.0](https://www.ipa.go.jp/security/guide/sme/ug65p90000019cbk-att/sme_guideline_v4.0.pdf); [GXO 解説 [secondary]](https://gxo.co.jp/column/ipa-generative-ai-security-chapter-sme-translation-20260601)
- The Tokyo Metropolitan Government's cybersecurity portal hosts an analysis of generative-AI governance and public guidance, with **SME adoption requirements and a template employee guideline**. — [東京都 サイバーセキュリティ (links/783)](https://www.cybersecurity.metro.tokyo.lg.jp/links/783/index.html)
- The JDLA 「生成AIの利用ガイドライン」 template was released 1 May 2023 as a first edition. It covers purpose, target services, prohibited uses, data-input cautions and output-use cautions, and is free from JDLA's resource library. No later revision date was confirmed. — [AIsmiley](https://aismiley.co.jp/ai_news/breaking-jdla-generative-ai-guideline-release/); [マイナビ](https://news.mynavi.jp/techplus/article/20230501-2669832); [MONOist](https://monoist.itmedia.co.jp/mn/spv/2305/10/news064.html)

### Inferences
- **Typical vendor-built set-up:** SME (data controller) → vendor (委託先, entrusted party) → Anthropic, Google or AWS (再委託先, sub-entrusted party, or cloud-exception provider).
  - The SME must supervise the vendor (APPI 委託先の監督).
  - The vendor must make sure the LLM provider's terms forbid training use. This is the PPC's 2023 check.
  - If the provider is a US entity that "handles" the data, the SME/vendor chain needs either consent or a contractual 基準適合体制 under Art. 28. In practice that means the provider's DPA and commercial terms, plus the vendor's own contract with the SME.
- The general understanding is that APPI's domestic 委託 exception (Art. 27(5)) does not by itself remove the Art. 28 requirement for foreign recipients. That is why the PPC guideline example builds 基準適合体制 by contract. Re-check the guideline text.
- **The safest posture for SME data:** a paid or commercial tier with no training, ZDR or the shortest retention available, Japan-region inference where possible (Bedrock `jp.` or Vertex Tokyo), masking or minimizing personal data before sending, and a written record of the Art. 28 basis and 外的環境の把握 (US regime) in the vendor's documentation.
- The AI推進法 adds no new compliance duties for SMEs or vendors. APPI and contracts remain the binding layer; the METI/MIC and IPA guidance is the "evidence of good practice" layer.

### Gaps
- No PPC Q&A was found that directly answers "is sending prompts to an LLM API with no-training terms a 提供?" Law firms disagree, so present it as a judgment call.
- Whether the APPI 3-year review (いわゆる3年ごと見直し) amendment has passed or changes AI-related rules as of Nov 2026: no information found.
- Exact v1.2 contents of the AI事業者ガイドライン and whether a newer version exists after Oct 2026 were not confirmed from METI's own page.
- Whether JDLA has published a revised template after 2023 was not confirmed.

## Q4. Practical measures vendors use to reassure SME buyers, and which ones SMEs actually ask about

### Takeaway
SME surveys show that worry about confidential data leaking through AI input is widespread, while technical controls are rare: one 2026 survey found 87.7% strongly worried but only 11.4% with automatic detection or masking. The measures that answer this worry, and that the official guidance supports, are:
- contractually guaranteed no-training on a commercial tier;
- short or zero retention;
- Japan-region processing;
- personal-data masking;
- per-user access control (especially for RAG);
- audit logs;
- an approved-tool allowlist and usage rules;
- confidentiality and entrustment (秘密保持 / 委託) clauses with deletion on termination;
- documented incident response.

No survey was found that ranks exactly which of these SMEs ask vendors about.

### Cited Findings
**SME concern levels**
- Yamanex survey (published 31 Aug 2026) of SME staff who use generative AI at work:
  - **87.7% feel strong anxiety about entering confidential information**;
  - only **11.4%** have a system that automatically detects or masks confidential data;
  - "leakage of internal or personal information" was a top concern at 26.0%, second to hallucination (31.3%);
  - "worried about security or leaks" was a top barrier to adoption at 26.7%, alongside cost at 25.3%.
  
  This is a vendor-run survey; the sample design was not checked. — [ヤマネックス 調査 2026](https://yamanex.co.jp/2026/08/31/sme-generative-ai-survey-2026/); [PR TIMES release](https://prtimes.jp/main/html/rd/p/000000004.000168596.html)
- Teikoku Databank (March 2026, per search summary):
  - among companies using generative AI, 33.5% cite information-leak risk, second to accuracy (50.4%);
  - among companies not promoting AI use, "can't rule out leak risk" was cited by 21.4% of SMEs and 32.6% of large firms.
  
  — reported via [サイバーセキュリティナビ [secondary]](https://blog.cbsec.jp/entry/2025/03/21/060000) and [kotukotu [secondary]](https://kotukotu.co.jp/blog/ai-kimitsujouhou-rouei-taisaku-20260911/) (the primary TDB page was not found)
- JIPDEC/ITR (14 March 2025): among companies using generative AI company-wide, the top concern (59.9%) was **confidential information, including personal data, being entered into generative AI and leaking outside**. The survey is not limited to SMEs. — [JIPDEC プレスリリース 2025-03-14](https://www.jipdec.or.jp/news/pressrelease/o66i7e00000011go-att/20250314.pdf)
- Tokyo Shoko Research: only about 25% of companies use generative AI, over 90% of those for efficiency, and lack of skilled staff is the main bottleneck. — [東京商工リサーチ](https://www.tsr-net.co.jp/data/detail/1201667_1527.html)

**Measures and their basis in guidance or vendor docs**
- **No training:** the PPC's 2023 warning explicitly tells businesses to confirm no machine-learning use. — [PPC](https://www.ppc.go.jp/news/press/2023/230602kouhou/)
  - Commercial commitments: Anthropic ([docs](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)), AWS Bedrock ([AWS](https://aws.amazon.com/bedrock/security-compliance/)), Gemini paid tier ([terms](https://ai.google.dev/gemini-api/terms)), Workspace ([Google](https://workspace.google.com/security/ai-privacy/)).
- **Zero or short retention:**
  - Anthropic ZDR via sales, with feature exclusions and the Covered Models exception ([Anthropic](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention); [Covered Models](https://support.claude.com/en/articles/15425996-data-retention-practices-for-covered-models));
  - Bedrock retention mode "none" ([AWS](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html));
  - Vertex `store=false` with logging off ([Google](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/vertex-ai-zero-data-retention)).
- **Japan-region processing:** Bedrock Japan CRIS (Tokyo and Osaka) for Claude ([AWS](https://aws.amazon.com/blogs/machine-learning/introducing-amazon-bedrock-cross-region-inference-for-claude-sonnet-4-5-and-haiku-4-5-in-japan-and-australia)); Vertex asia-northeast1 with in-region ML processing for Gemini ([Google release notes](https://docs.cloud.google.com/gemini-enterprise-agent-platform/release-notes)).
- **Access control and data inventory for RAG** (who can retrieve which documents), recommended by IPA. — [IPA テキスト生成AI ガイドライン](https://www.ipa.go.jp/jinzai/ics/core_human_resource/final_project/2024/generative-ai-guideline.html)
- **Allowlist of approved AI services and human review of outputs**, from IPA's SME guideline as summarized. — [IPA SME guideline v4.0](https://www.ipa.go.jp/security/guide/sme/ug65p90000019cbk-att/sme_guideline_v4.0.pdf); [GXO [secondary]](https://gxo.co.jp/column/ipa-generative-ai-security-chapter-sme-translation-20260601)
- **Masking or detecting confidential data before sending:** only 11.4% of SMEs have it, per Yamanex, which makes it a differentiator. — [ヤマネックス](https://yamanex.co.jp/2026/08/31/sme-generative-ai-survey-2026/)
- **Usage rules and employee guideline templates:** JDLA template ([AIsmiley](https://aismiley.co.jp/ai_news/breaking-jdla-generative-ai-guideline-release/)); Tokyo SME template ([東京都](https://www.cybersecurity.metro.tokyo.lg.jp/links/783/index.html)).
- **Contract basis for foreign providers:** a contractual 基準適合体制 plus periodic (for example annual) checks under APPI Art. 28(3). — [PPC ガイドライン](https://www.ppc.go.jp/personalinfo/legal/guidelines_offshore/); [PPC FAQ 2-5-10](https://www.ppc.go.jp/all_faq_index/faq2-q5-10/)

### Inferences
- **The gap SMEs feel is "I'm afraid of pasting secrets, and I have no technical guard."** A vendor-built in-house AI fills that gap directly by putting the guardrails in the system rather than relying on employee discipline:
  - commercial API with no training;
  - masking of personal data such as names, My Number and phone numbers before sending;
  - per-user document permissions;
  - full audit logs on the vendor side;
  - optional Japan-region routing.
- **Suggested one-page 「データの取扱いについて」 sheet for SME buyers, built from the sources above:**
  1. Which model or provider and which contract tier, with the "no training" clause cited.
  2. Where processing happens (Japan via Bedrock `jp.` or Vertex Tokyo, or US).
  3. Provider retention (ZDR, 7 or 30 days, Covered Models exception) and the vendor's own log retention.
  4. Masking of personal data.
  5. Access control and SSO; audit logs and who can see them.
  6. 委託契約 / NDA terms, sub-processor list (Anthropic, AWS, Google), and the APPI Art. 28 basis.
  7. Data deletion on termination, with a deletion certificate.
  8. Incident contacts and the timeline for notifying the client (matching the client's own PPC reporting duty).
- Vendors should avoid free-tier keys entirely and say so in writing. The Gemini free tier allows human review and product-improvement use.

### Gaps
- **No survey was found that lists the specific questions SMEs put to AI vendors** (for example how often they ask about Japan-region processing vs no training vs deletion). Evidence is limited to general worry and adoption barriers. A primary interview or survey of target SMEs would close this gap.
- The Teikoku Databank primary report was not located; its figures come from secondary summaries.
- No Japanese guidance was found that specifies audit-log retention periods or incident-response timelines for SME AI systems. APPI's general leak-reporting rules apply but were not researched here.

## Q5. Known incidents and concerns that shape SME fears

### Takeaway
The best-known incident is Samsung's April–May 2023 leak, in which engineers pasted source code and meeting content into ChatGPT and Samsung then banned generative AI on company devices. In Japan, the PPC's June 2023 warning and its guidance to OpenAI publicly tied generative AI to privacy risk. Together with the 2025 consumer-terms changes at AI providers, these feed the "AI will learn our secrets" fear that vendors must address.

### Cited Findings
- In April 2023, Samsung engineers uploaded internal source code to ChatGPT. Another employee fed in a recorded meeting to generate minutes. An internal survey found **4% of employees had pasted sensitive data** (including source code and client data) at least once. In early May 2023, Samsung banned ChatGPT and similar chatbots on company-owned devices and internal networks, with dismissal possible for violations. — [Bloomberg 2023-05-02](https://bloomberg.com/news/articles/2023-05-02/samsung-bans-chatgpt-and-other-generative-ai-use-by-staff-after-leak); [CSO Online](https://www.csoonline.com/article/3695170/samsung-bans-staff-ai-use-over-data-leak-concerns.html); [Japan Times](https://www.japantimes.co.jp/news/2023/05/02/business/tech/samsung-bans-chatgpt-workplace-use)
- **[conflict]** Reports differ on whether the ban was temporary (The Register; Fortune, which cites Samsung's later clarification) or indefinite (Bangkok Post). — [The Register](https://www.theregister.com/2023/05/02/samsung_generative_ai_ban/); [Fortune](https://fortune.com/2023/05/02/samsung-bans-employee-use-chatgpt-data-leak/); [Bangkok Post](https://www.bangkokpost.com/life/tech/2562014/samsung-bans-staff-use-of-ai-over-data-leak)
- The PPC's June 2023 warning and its guidance to OpenAI on 要配慮個人情報 received wide Japanese media coverage. — [PPC](https://www.ppc.go.jp/news/press/2023/230602kouhou/); [Impress Watch](https://www.watch.impress.co.jp/docs/news/1505816.html)
- Anthropic's 2025 consumer-terms update allows training on consumer chats if the user allows it. This feeds the general perception that "AI providers train on what you type," even though commercial and API use is excluded. — [Anthropic](https://www.anthropic.com/news/updates-to-our-consumer-terms)
- Free-tier Gemini API or AI Studio data can be read by human reviewers. A forum user who entered sensitive personal data into free-tier AI Studio later asked for deletion, a real example of the "shadow AI" risk. — [Gemini API terms](https://ai.google.dev/gemini-api/terms); [Google AI Developers Forum [secondary]](https://discuss.ai.google.dev/t/request-for-data-deletion-sensitive-personal-information-processed-via-google-ai-studio-free-tier/107390)
- Among Japanese companies using AI company-wide, the top concern is confidential data entered into generative AI leaking outside (59.9%). — [JIPDEC 2025-03-14](https://www.jipdec.or.jp/news/pressrelease/o66i7e00000011go-att/20250314.pdf)

### Inferences
- **The fear centres on employees pasting data into consumer or free chatbots**, not on breaches at the model providers. A sanctioned in-house AI with a commercial API is therefore also a fix for shadow AI. Vendors can pitch it as "give staff a safe channel, then ban the unsafe ones," which is the allowlist approach IPA recommends.
- Because headlines blur consumer and commercial terms, vendors should explain the difference in plain Japanese, with links to the provider pages.

### Gaps
- No well-documented **Japanese SME-specific** generative-AI leak incident was found in this session. Searches turned up the Samsung case and general surveys only.
- No incident was found in which an API provider (Anthropic, Google or AWS) leaked commercial API customer data. Absence of evidence was not formally checked.
