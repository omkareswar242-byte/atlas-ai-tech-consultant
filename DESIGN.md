# ATLAS design

## 1. One source for three business decisions

A small software services team receives questions that sound similar but call for different decisions. “Where do I change our logo?” has a verifiable product answer. “Refund this charge” requires an authorized billing decision. “Build search like our competitor's” starts a discovery conversation. An agent that handles these as interchangeable text-completion tasks can give three fluent but commercially misleading answers.

ATLAS assigns ownership of product evidence to one Knowledge Brain. The inbox owns the reply and its approval. The scope service owns estimates, changes and proposal revisions. A reviewer can inspect a specific article section or transcript passage at each decision. An answer from a support article never authorizes a transfer of money or approval of a client proposal.

```mermaid
flowchart TD
    S["Sitemap and screenshots"] --> K["Knowledge API"]
    K <--> D["Section index and expert records"]
    I["Inbox review"] --> K
    M["Meeting analysis"] --> K
    I --> O["Reviewed local outbox"]
    M --> V["Versioned proposal"]
    V --> H["Human approval and export"]
```

The submission uses Python for all three assignment tasks, a permitted alternative in the supplied guide. It continues the original repository's Python implementation and JavaScript interface. The current review desk serves ordinary HTML, CSS and JavaScript from FastAPI. It gives an interviewer a single process to start. The previous React and Streamlit views remain available as earlier interfaces.

## 2. Evidence acquisition and retrieval

The starter library contains concise, independently written notes on nine official articles. Every section carries an article identifier, publisher URL and heading. The search-results screenshot also has a source image link and a reviewed description. This gives the evaluator reproducible evidence even when the site changes or is unavailable.

The crawler accepts the publisher sitemap and traverses nested sitemaps. It deduplicates by numeric article ID, limits work to three concurrent pages, spaces outgoing requests and obeys robots rules. It records article-level outcomes so a failed fetch can be diagnosed separately. A full sitemap discovery must succeed and yield articles before missing pages can be deactivated. A limited trial leaves omissions alone. A content hash avoids replacing identical material. A saved modification date can skip a fetch. If a server supplies no dates, the job fetches and hashes its pages again. Changed bytes served from an unchanged image URL may go undetected if the parent article stays unchanged.

The parser removes navigation, gathers content under headings and keeps row headings with table values. Longer text blocks have limited token overlap. Image sections retain the closest text and the source URL. In Claude mode the crawler retrieves approved image types and sends visible pixels plus context to the vision model. Unreadable controls should remain uncertain. Offline ingestion uses publisher-provided alt text. The seeded screenshot description is a manually curated example, separate from a live vision measurement.

Sections are encoded as word and phrase TF-IDF vectors. A fixed-seed truncated singular-value decomposition produces dense latent semantic analysis vectors. The database holds those vectors and their revision. A single-process cache holds the fitted transforms and cosine-search matrices. An update invalidates the cache. Exact search is adequate for this small corpus and needs no hosted vector service. A full corpus warrants measuring memory, cold-build time and approximate-vector search before increasing scale.

The default ranking combines lexical and latent similarity. A score floor and a minimum overlap gate limit weak matches. Offline generation quotes the top matching section. Claude receives indexed passages and must return a JSON answer with valid citation indices. Empty citations or unavailable model output produce an escalation. Word overlap can still miss a qualifier or join two concepts incorrectly. The displayed score is a retrieval signal. The tests include unsupported questions that share product vocabulary.

## 3. Review, feedback and scope control

The inbox first checks intent and risk, then calls the Knowledge API. Financial requests receive a billing-review reply. A how-to draft can reuse an evidenced product answer. The local outbox records the approved text, original draft, reviewer, correction reason and time. A single SQLite transaction records both the decision and delivery. A repeated identical approval is idempotent. A different decision for an already reviewed message produces a conflict.

The category counter compares trimmed message text. A grounded, low-risk and unchanged approval advances the streak. Edits, rejections, escalations and failed grounding interrupt it. The how-to category becomes eligible after 20 qualifying reviews. An explicit configuration switch enables simulated delivery. A correction requesting shorter replies selects a versioned concise style for later messages of that category without copying the customer's personal content. The regression suite checks the shorter response and continued approval requirements.

Meeting analysis works in stages. The analyzer retains the transcript, extracts requests and questions, and associates them with line numbers and verbatim passages. The live path groups long text into bounded batches. The offline path recognizes common directory project topics, preserves unclear requests for clarification and uses stable topic IDs. Separate requirements about the same topic can collapse together. Human review is particularly important when two people disagree or propose competing requirements.

The feasibility stage calls the Knowledge API for each changed requirement. A small set of configuration requests can become documented configuration when their expected article is present. A related article produces an investigation lead. The estimation stage then assigns a low, likely and high range to each scoped task. Undocumented work receives discovery hours. Payment and event-data dependencies add a separate validation task. The assumptions are inspectable and the totals are summed by code. The ranges are planning heuristics pending expert calibration.

Follow-ups apply a patch to the most recent **approved** baseline. Silence retains existing deliverables. An explicit removal deletes a deliverable from the draft. A new deliverable is marked out of scope and a changed target is recorded separately. A version check catches competing changes while analysis was in progress. Export checks the approval status of the requested version. Historical versions preserve their original transcript, reviewer, timestamp and change report.

## 4. Decisions and operating limits

SQLite keeps review evidence portable and supports atomic decisions on one local workstation. Local API transport still serializes and validates the Knowledge contract. Setting a service origin switches to a real network HTTP client with timeouts. A provider outage can lead to an expert handoff or service error. The application never substitutes a successful live completion after a provider error.

The demo uses a local delivery sink because real mail is unnecessary for verifying routing, correction and duplicate prevention. The default launch binds to loopback. Multi-user hosting needs authentication, access controls, a retention policy and separate authorization for billing or client communication. Production email delivery would need an idempotent provider integration and reconciliation after timeouts.

Two Claude models can be compared through the evaluation command with the same cases and caller-supplied rates. Until live runs and human judgments are available, no claim is made about which Claude model gives the best quality or lowest cost. Review the live screenshot pipeline, missed near-domain questions and actual delivery estimates with experienced staff before relying on the system for real commitments.
