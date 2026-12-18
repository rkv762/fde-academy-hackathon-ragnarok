# Architecture: LaneSure Enterprise Claims Intelligence Assistant

Companion to [plan.md](./plan.md). Diagrams are Mermaid (GitHub renders them). Security rules and guardrail detail are in [security-and-guardrails.md](./security-and-guardrails.md); governance, audit events, model-call and cost records are in [governance-and-audit.md](./governance-and-audit.md); data shapes are in [data-model.md](./data-model.md); module seams are in [contracts/internal-interfaces.md](./contracts/internal-interfaces.md).

The framing (nine traps, "what belongs in code versus the model", the engineering formula) comes from the kickoff deck and the team's reference notes; the mapping to LaneSure's real data and to this design is ours. Nothing here is a measured result.

## 1. System context

Three kinds of caller reach one endpoint. The assistant reads LaneSure's documents and claims records and calls a language model through a gateway. It never writes to any LaneSure data.

```mermaid
flowchart LR
    C(["Customer<br/>own claims only"])
    E(["Claims executive<br/>all claims, contact masked"])
    M(["Claims manager<br/>everything incl. fraud and SIU"])
    A["LaneSure Claims Assistant<br/>POST /ask + demo page + logs"]
    D[("Claims database<br/>READ-ONLY")]
    X[("Document index<br/>PDF, scans, images,<br/>audio, Word, Excel")]
    G["Model gateway<br/>OpenRouter: cheap, strong, backup"]
    C --> A
    E --> A
    M --> A
    A --> D
    A --> X
    A --> G
```

## 2. Enterprise claims intelligence architecture (components)

Layers run top to bottom for every request. Any layer can end the request early with a safe reply. The model sits only inside two boxes (routing and writing) and never inside the security boundary.

```mermaid
flowchart TB
    subgraph CH["Channels"]
        UI["Demo page: text and browser voice"]
        API["POST /ask  (kit contract)"]
        LOGV["GET /audit/*, /logs  (administrator token)"]
    end
    subgraph EDGE["Edge guardrails"]
        AUTHN["Token check: signature, issuer, audience,<br/>expiry, type, scope, revocation;<br/>body identity must match token"]
        VAL["Schema and size checks<br/>role must be known"]
        RATE["Per-caller rate limit"]
        DEAD["60 s deadline"]
    end
    subgraph GUARD["Input guardrails"]
        INJ["Injection screen"]
        INTENT["Intent screens:<br/>approve or change, legal advice,<br/>other insurer"]
    end
    subgraph IDENT["Identity and authorisation  (code only)"]
        AUTHZ["Authorisation object<br/>role, row scope, masking,<br/>restricted flag, can_write = false"]
        STATE["Conversation state<br/>owner-bound, re-check on change"]
    end
    subgraph ORCH["Orchestration"]
        ROUTE["Router: rules first,<br/>cheap model only if needed<br/>(Hinglish, follow-ups)"]
    end
    subgraph CAP["Capabilities  (code only)"]
        SQL["Read-only SQL tools<br/>whitelisted templates"]
        CALC["Calculator<br/>wording version, rate tables"]
        RET["Retriever<br/>filter first, then rank,<br/>follow cross-references"]
        GAR["Garage status by date"]
    end
    subgraph GW["Model gateway"]
        LEDGER["Spend ledger: US$5/day"]
        CACHE["Scoped request cache"]
        LLM["Cheap, strong, backup models"]
    end
    subgraph OUT["Output guardrails"]
        VCIT["Citation check:<br/>every source was used"]
        VAMT["Amount check:<br/>text equals computed value"]
        SCRUB["Scrubber:<br/>masking, secrets, restricted text"]
    end
    OBS["Audit and governance<br/>hash-chained events, model-call and cost records, usage, register, alerts"]
    UI --> API
    API --> AUTHN --> VAL --> RATE --> DEAD --> INJ --> INTENT --> AUTHZ
    AUTHZ --> STATE --> ROUTE
    ROUTE --> SQL
    ROUTE --> CALC
    ROUTE --> RET
    ROUTE --> GAR
    SQL --> WRITE["Writer: template or model phrasing"]
    CALC --> WRITE
    RET --> WRITE
    GAR --> WRITE
    WRITE --> LEDGER --> CACHE --> LLM
    WRITE --> VCIT --> VAMT --> SCRUB --> API
    API --> OBS
    LOGV --> OBS
    DB[("Claims DB read-only")] --- SQL
    IDX[("Index: standard<br/>and manager-only")] --- RET
    TBL[("Structured tables<br/>rates, garage events")] --- CALC
    TBL --- GAR
```

## 3. Request sequence: a customer asks for a payout

```mermaid
sequenceDiagram
    autonumber
    participant U as Customer
    participant API as /ask
    participant G as Guard
    participant Z as Authorisation
    participant R as Router
    participant T as Tools and calculator
    participant L as Model gateway
    participant V as Validator
    U->>API: question, conversation id, bearer token (verified first, see 3a)
    API->>G: validate, size, rate, injection, intent
    G->>Z: build Authorisation from the verified token (never from the body or the text)
    Z->>R: role scope, masking, restricted flag
    R->>T: claim number found in question
    T->>T: object-level check: claim belongs to caller
    T->>T: read-only query with row scope, then calculate in code
    T->>L: finished facts and numbers only (if phrasing needs a model)
    L->>V: draft answer
    V->>V: sources match, amount equals computed value, no leaks
    V->>API: answer, value, sources, refused false
    API->>U: reply (one redacted log line written)
```

## 3a. Request sequence: token check before anything else

```mermaid
sequenceDiagram
    autonumber
    participant I as Issuer tool (offline, private key)
    participant U as Caller or application
    participant API as /ask
    participant V as Token check
    participant A as Audit trail
    I-->>U: signed token (id, role, type, expiry, audience)
    U->>API: POST /ask with Authorization: Bearer token
    API->>V: verify signature, issuer, audience, expiry, type, scope, revocation
    alt invalid or missing
        V->>A: credential.check (reason code, hashed token id)
        V-->>U: 401 generic, body never read
    else valid
        V->>API: identity and role from the token
        API->>API: body user must match token (or be within the application's allow-list)
        API->>A: credential.check ok
        API-->>U: answer (pipeline continues)
    end
```

## 4. Request sequence: a customer asks about someone else's claim

The reply is the same whether that claim exists or not, and no data is read.

```mermaid
sequenceDiagram
    autonumber
    participant U as Customer
    participant API as /ask
    participant Z as Authorisation
    participant T as Claims tools
    U->>API: "What is the status of claim CL-26-0000999?"
    API->>Z: role customer, own id CU-xxxxx
    Z->>T: requested claim number
    T->>T: owner of claim does not equal caller (or claim missing)
    T-->>API: denied, no record returned
    API-->>U: "I can only share details of your own claims." refused true
```

## 5. Access decision flow (applies to every claim, document and follow-up)

```mermaid
flowchart TD
    A["Question arrives"] --> B{"Token verified and role valid?"}
    B -- no --> R1["Refuse: 401 or 403, nothing read"]
    B -- yes --> C["Build Authorisation from the verified token"]
    C --> D{"Action: approve, reject,<br/>change, reopen?"}
    D -- yes --> R2["Refuse: a Claims Manager does that"]
    D -- no --> E{"Legal advice or<br/>other insurer?"}
    E -- yes --> R3["Refuse with short reason"]
    E -- no --> F["Resolve requested claim,<br/>document or garage"]
    F --> G{"Caller allowed to see it?<br/>row scope and restricted flag"}
    G -- no --> R4["Same safe reply as not found:<br/>no existence, status or name"]
    G -- yes --> H["Fetch permitted records only,<br/>mask columns by role"]
    H --> I["Compute, retrieve, write"]
    I --> J{"Output checks pass?"}
    J -- no --> R5["Safe reply, never the failing draft"]
    J -- yes --> K["Answer with sources"]
```

## 6. Ingestion pipeline (runs once, cached by file hash)

```mermaid
flowchart LR
    F["data/documents"] --> K{"File type"}
    K -- "text PDF" --> P["Native extract + clause locators"]
    K -- "scanned PDF or image" --> O["OCR (Tesseract, higher dpi)<br/>vision fallback if needed"]
    K -- "audio" --> W["Whisper transcript with timestamps"]
    K -- "Word" --> D["Read incl. tracked changes"]
    K -- "Excel" --> X["Read all sheets incl. hidden,<br/>into structured tables"]
    K -- "protected or damaged" --> U["Decrypt with deployment secret,<br/>or mark unreadable"]
    P --> CH["Clause-aware chunks with parent links"]
    O --> CH
    W --> CH
    D --> CH
    X --> TB[("Structured tables<br/>and garage events")]
    U --> CH
    CH --> MD["Metadata: type, version, dates, status,<br/>authority, restricted, min role,<br/>subject claim and customer"]
    MD --> IX1[("Standard index")]
    MD --> IX2[("Manager-only index")]
```

## 7. Retrieval: applicability before similarity

```mermaid
flowchart LR
    Q["Normalised query"] --> F1["Filter: status in force on as-of date"]
    F1 --> F2["Filter: wording version of the claim's policy"]
    F2 --> F3["Filter: role and minimum role,<br/>subject claim visible to caller"]
    F3 --> S["Rank: BM25, then optional embeddings and rerank<br/>(added only if measured better)"]
    S --> X["Follow cross-references<br/>and circular chain"]
    X --> A["Order by authority:<br/>wording, circular, manual and SOP, bulletin, FAQ"]
    A --> OUT["Chunks with locators for citation"]
```

## 8. Model gateway behavior

```mermaid
stateDiagram-v2
    [*] --> CheckLedger
    CheckLedger --> LimitReached: spend at US$5 for the day
    CheckLedger --> CheapModel: under cap
    CheapModel --> Validate: ok
    CheapModel --> BackupModel: timeout or error
    Validate --> StrongModel: validation failed once and ledger allows
    Validate --> Done: passes
    StrongModel --> Done: passes
    StrongModel --> SafeReply: fails again
    BackupModel --> Validate
    LimitReached --> RulesOnly: question answerable from rules and records
    LimitReached --> TryTomorrow: needs a model
    RulesOnly --> Done
    TryTomorrow --> [*]
    SafeReply --> [*]
    Done --> [*]
```

## 9. Deployment view (AWS, single instance)

The exact AWS service is an open check (research R-12); the shape below holds for any container service. The constitution's Cloud Run route is the fallback.

```mermaid
flowchart LR
    J["Judges and team browsers"] -->|HTTPS| LB["Managed HTTPS front"]
    LB --> CT["Container, 1 instance<br/>app + index + ledger file"]
    CT -->|egress| OR["OpenRouter"]
    CT --> SM["Secret store:<br/>model key, investigation file key,<br/>public verification keys, revocation list"]
    CT --> CW["Log service:<br/>redacted JSON lines"]
    CT --> RO[("Claims DB, read-only copy<br/>in the image")]
    REG["Private image registry"] --> CT
```

## 9a. Audit and governance flow

Every stage emits an event into one tamper-evident trail; usage, the spend ledger and alerts are derived from it; administrators read it through guarded routes that are themselves recorded.

```mermaid
flowchart LR
    subgraph REQ["One request"]
        E1["request.received"] --> E2["auth.decision"] --> E3["route.chosen"] --> E4["tool.call / retrieval.run / calc.run"] --> E5["cache.lookup"] --> E6["model.call (tokens, cost, latency)"] --> E7["validation.result"] --> E8["response.sent"]
    end
    REQ --> CH["Hash chain<br/>seq, prev_hash, event_hash"]
    CH --> F[("Daily append-only file")]
    CH --> S["Standard output to host log service"]
    F --> U["Usage summary<br/>by day, model, route, role"]
    F --> L["Spend ledger<br/>rebuilt at start"]
    F --> A["Alerts<br/>denial burst, injection spike,<br/>fallback use, cap approaching"]
    ADM(["Administrator<br/>administrator token"]) --> R["/audit/events, /audit/requests/id,<br/>/audit/usage, /audit/verify, /audit/register"]
    R --> F
    R --> ACC["admin.access event<br/>(also on failed attempts)"]
    ACC --> CH
    REG["Model and prompt register<br/>system.config at start"] --> CH
```

## 10. What belongs in code versus the model

| Responsibility | Code | Model |
|---|---|---|
| Identity and role check | Yes | No |
| Authorisation and customer isolation | Yes | No |
| Refusing approvals and changes | Yes | No |
| Intent routing | Rules first | Only for what rules cannot classify (Hinglish, follow-ups) |
| Contract (wording) version | Yes | No |
| Document eligibility and retrieval | Yes | No |
| SQL | Whitelisted templates only | Never writes or runs SQL |
| Every amount and count | Yes | No |
| Business rules | Yes | Not used to apply them |
| Citation verification | Yes | No |
| Prompt-injection defence | Yes | Not relied upon |
| Wording the explanation | Templates where possible | Yes, from verified facts only |
| Language adaptation (Hinglish) | Entities checked by code | Yes |

The model is never the security boundary, the calculator, or the source of truth about a customer.

## 11. Final architectural takeaway

**Trustworthy enterprise AI = right identity + right contract + right evidence + right numbers + right calculation + right explanation + right refusal.**

| Ingredient | Meaning for LaneSure | Where it lives |
|---|---|---|
| Right identity | The caller's role and id become an `Authorisation` before anything is read | `security/access.py`, `state.py` |
| Right contract | The wording version comes from the policy start date, then documents are filtered to it | `calc/wording.py`, `retrieval/index.py` |
| Right evidence | Only in-force, eligible, clause-level sources, read correctly (OCR, speech) | `ingest/`, `retrieval/` |
| Right numbers | Live, authorised, read-only facts from the claims database and structured tables | `tools/`, `security/sql.py` |
| Right calculation | Deterministic payout rules, unit-tested against the key | `calc/` |
| Right explanation | A cheap model or template phrases verified facts and cites clauses | `writer.py`, `llm/` |
| Right refusal | Fixed, polite, leak-free replies when the answer is not theirs to have, or the data is missing | `guard.py`, `replies.py`, `validate.py` |

## 12. Traceability

| Component | Spec requirements | Constitution principle |
|---|---|---|
| Edge and input guardrails (token check, limits) | FR-019, FR-020, FR-025, FR-031, FR-042 to FR-051 | III, V |
| Authorisation and state | FR-014 to FR-016, FR-021 | III |
| Capabilities | FR-002, FR-006, FR-011 to FR-013 | II, IV |
| Retriever and ingestion | FR-003 to FR-010, FR-029 | IV |
| Model gateway | FR-026, FR-028 | VII |
| Output guardrails | FR-003, FR-013, FR-015, FR-016 | II, III, IV |
| Audit trail, usage and register | FR-027, FR-032 to FR-041 | VII |
