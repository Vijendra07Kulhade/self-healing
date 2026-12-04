# Incident classification taxonomy research

Research date: 2026-11-30. Scope: evidence for the first log-analysis domain package of a general-purpose agent harness. This is research and a proposed normalization, not an implemented schema.

## Verified primary sources

- **Azure ARTS / AutoARTS (USENIX ATC 2023)** is the strongest taxonomy foundation here. The study analyzed over 2,000 incidents across more than 450 Azure services and argues that one root-cause tag misses contributing factors. ARTS is hierarchical; AutoARTS assists postmortem tagging. Its evidence is completed incident reports, so applying it to incomplete live logs requires validation. [Microsoft publication](https://www.microsoft.com/en-us/research/publication/autoarts-taxonomy-insights-and-tools-for-root-cause-labelling-of-incidents-in-microsoft-azure/), [paper](https://www.usenix.org/system/files/atc23-dogga.pdf), [authors' taxonomy](https://autoarts-rca-taxonomy.github.io/).
- **Exact ARTS family labels:** `Architecture`, `Auth`, `Authoring`, `Datacenter`, `Dependency`, `Deployment`, `Detection`, `Load`, `Performance`, `Process`. The CSV also contains `Duplicate` and `ToBeAnalyzed`, which are administrative states rather than technical defect families. Exact examples include `Authoring.Code.Bug`, `Authoring.Code.Bug.Change`, `Authoring.Code.Bug.Latent`, `Authoring.Config.InvalidValue`, `Auth.Cert.Expiry`, and `Detection.Monitoring.InsufficientTelemetry`. This mixes design, implementation, operational, and contributing-factor perspectives rather than defining mutually exclusive error types. [Published CSV](https://autoarts-rca-taxonomy.github.io/taxonomy.csv).
- **RCACopilot (EuroSys 2024)** separates alert-type routing and diagnostic collection from root-cause category prediction. Its Table 1 uses service-specific categories, including `CodeRegression`, `AuthCertIssue`, `HubPortExhaustion`, `DeliveryHang`, `MaliciousAttack`, and `FullDisk`; these are not a universal cloud taxonomy. Section 4.2 describes human-assigned categories. Figure 9 includes an unseen-incident option. Its socket example requires metrics beyond error logs and stack traces, supporting additional evidence collection before diagnosis. [Paper, §§4.1–4.2, Table 1, Figures 6 and 9](https://tianyin.github.io/pub/rca-copilot.pdf), [Microsoft publication](https://www.microsoft.com/en-us/research/publication/automatic-root-cause-analysis-via-large-language-models-for-cloud-incidents/).
- **Meta's June 2024 incident-response article** ranks candidate culprit code changes using retrieval followed by an LLM; it does not publish a general defect taxonomy. It supports a later change-investigation step after establishing a code-change hypothesis. Meta also describes explainability, responder validation, and withholding low-confidence recommendations. [Engineering at Meta](https://engineering.fb.com/2024/06/24/data-infrastructure/leveraging-ai-for-efficient-incident-response/).

## Proposed normalized categories — local design, not source labels

The following is a candidate crosswalk for a log-analysis domain package. Names and routing semantics are project proposals; source links justify analogous families, not an industry-standard enum. Preserve the original source tag separately if importing labeled incidents.

| Proposed label | Intended meaning | Source analogue |
| --- | --- | --- |
| `code_defect` | Evidence implicates application, tool, or harness implementation logic. | ARTS `Authoring.Code.Bug`; RCACopilot `CodeRegression`. |
| `configuration_defect` | Invalid, missing, incompatible, or incorrectly scoped configuration. | ARTS `Authoring.Config`. |
| `dependency_failure` | A required upstream service fails or becomes unavailable. | ARTS `Dependency`. |
| `infrastructure_failure` | Hardware, network, or datacenter failure. | ARTS `Datacenter`. |
| `capacity_or_load` | Demand exceeds capacity or resources are exhausted. | ARTS `Load`; RCACopilot `HubPortExhaustion` / `FullDisk`. |
| `authentication_or_authorization` | Credentials, certificates, identity, or access permissions fail. | ARTS `Auth`. |
| `deployment_failure` | Rollout, sequencing, version selection, or rollback fails. | ARTS `Deployment`. |
| `architecture_limitation` | Design prevents adequate isolation, recovery, or resilience. | ARTS `Architecture`. |
| `security_incident` | Evidence of malicious activity or exploitation. | RCACopilot `MaliciousAttack`. |
| `model_defect` | Failure attributable to an AI/ML model in the diagnosed system, such as model quality regression or incorrect predictions. This excludes the diagnostic harness's own reasoning. | Project-specific extension; no matching label in the inspected ARTS CSV or cited RCACopilot / Meta categorization descriptions. |

Crosswalk evidence: [ARTS CSV](https://autoarts-rca-taxonomy.github.io/taxonomy.csv), [RCACopilot Table 1](https://tianyin.github.io/pub/rca-copilot.pdf). The absence of `model_defect` in these inspected sources is not evidence that the term is unused everywhere.

## Decisions to carry into the design

Recommendations, not claims of an established standard:

- Keep classification definitions in the log-analysis domain package; the general harness should execute workflows and carry their typed results.
- Separate observed symptom, suspected causal category, affected component, and workflow disposition. A timeout alone should not force `code_defect`, `dependency_failure`, or `model_defect`.
- User-confirmed requirements: return multiple contributing labels, attach evidence, and represent insufficient evidence explicitly. A diagnosis status such as `hypothesis`, `confirmed`, or `insufficient_evidence` is a candidate representation. ARTS motivates multiple factors; RCACopilot supplies an unseen-case precedent, not a calibrated uncertainty policy. [AutoARTS publication](https://www.microsoft.com/en-us/research/publication/autoarts-taxonomy-insights-and-tools-for-root-cause-labelling-of-incidents-in-microsoft-azure/), [RCACopilot Figure 9](https://tianyin.github.io/pub/rca-copilot.pdf).
- User-confirmed meaning: `model_defect` concerns the observed system's AI/ML model. Require prediction-quality, evaluation, or model-version evidence before assigning it; distinguish model behavior from serving infrastructure outages, input-data issues, integration code bugs, and model configuration errors. These attribution rules are local proposals; the cited incident sources do not define them.
- Keep `Detection`, `Performance`, and `Process` available as contributing-factor or impact annotations rather than silently dropping them during normalization. Final placement needs examples: excess latency describes an outcome, while missing telemetry limits the investigation. [ARTS CSV definitions](https://autoarts-rca-taxonomy.github.io/taxonomy.csv).

Verification: inspected the public CSV directly for exact family names and model-related tag names; no model-named tag was found. The CSV has repeated tag rows and whitespace variations, so it should be versioned and normalized deliberately if adopted. [ARTS CSV](https://autoarts-rca-taxonomy.github.io/taxonomy.csv).
