# UX Design: Role Workspaces

Companion to [spec.md](./spec.md). This is the design intent: who uses what, how screens are organised, how they look and behave, and the rules that keep them consistent. Technology choices are in [plan.md](./plan.md).

## 1. Design principles

1. **Calm and exact.** This is a claims desk. Screens are quiet, dense where staff need it and spacious where customers need reassurance. Numbers are never decorative.
2. **The money line is always explained.** Wherever an amount appears, one click shows how it was reached and which clause says so.
3. **Role is visible, limits are honest.** The role is always on screen. When something is not available the screen says so plainly; it never hints at what exists behind it.
4. **Read, don't act.** No button changes a claim. Where a decision belongs to someone else, the screen says who and why (authority indicator).
5. **One pattern per job.** Lists look like lists, detail looks like detail, in every workspace. A person who moves from executive to manager recognises everything and finds only more.
6. **Never colour alone.** Status is text plus an icon shape plus colour.
7. **Show the source.** Every assistant answer and every rule-based figure offers its source in one click.

## 2. Personas and what each needs first

| Persona | Core job | First thing they need on screen |
|---|---|---|
| Customer | "Where is my claim and what will I get?" | Their claims with a plain-word status, then the amount and why |
| Claims executive | Work through claims quickly and correctly | A filterable queue, then the facts of one claim and who approves |
| Claims manager | Decide on claims that need a manager | The "waiting for a manager" list, then the claim with flags and full contact |
| Administrator | Keep the service trustworthy and control access | Health, cost against the cap, alerts, then audit and accounts |

## 3. Information architecture

```
Sign in
 └─ App shell (role-aware)
     ├─ Customer ........ My claims → Claim detail → [Ask panel]
     │                    Help (how answers work, privacy note)
     ├─ Executive ....... Claims queue → Claim detail → [Ask panel]
     │                    Search · Garage network · Ask (full page)
     ├─ Manager ......... Waiting for a manager → Claim detail (restricted sections) → [Ask panel]
     │                    Portfolio summary · Claims queue · Search · Garage network · Ask
     └─ Administrator ... Overview · Audit trail · Usage and cost · Alerts
                          Register · Accounts · Request trace
     (every role) ...... Account menu: my password, language, theme, sign out
```

Navigation shows only the role's entries (the server enforces the same limits). Deep links to a claim work for any role that may see it.

## 4. App shell

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ [LS] LaneSure  Claims Desk          Search claim or policy…   EN|हि  ◐  ID ▾ │ top bar
├───────────────┬──────────────────────────────────────────────────────────────┤
│ ▣ Claims      │  Page title                                    [role chip]   │
│ ◫ Waiting (7) │  ───────────────────────────────────────────────────────────  │
│ ◔ Summary     │                                                              │
│ ⌕ Garages     │            workspace content                                 │
│ ✦ Ask         │                                                              │
│               │                                                              │
│ Session 52m   │                                                              │ 
└───────────────┴──────────────────────────────────────────────────────────────┘
```

- **Top bar**: product mark, global search (staff only), language switch, theme switch, account menu (ID, role, change password, sign out).
- **Side navigation** (desktop and tablet): role entries with counts where they help (for example "Waiting for a manager (7)"); on phones it becomes a bottom bar of up to four items plus "More".
- **Session timer** quietly at the foot of the navigation; turns into a clear banner with "Stay signed in" in the last five minutes.
- **Role chip** next to the page title: Customer, Claims executive, Claims manager, Administrator.
- A fixed footer line on every screen for staff: "This screen shows information only. Decisions are taken in the claims system."

## 5. Screens by role

### 5.1 Customer: My claims

```
My claims                                                          [Customer]
┌────────────────────────────────────────────────────────────────────────────┐
│ CL-26-0001231   Repair assessed            Loss 24 Oct 2026     ₹12,800     │ →
│ CL-26-0005404   Intimated                  Loss 02 Dec 2026     Not yet     │ →
└────────────────────────────────────────────────────────────────────────────┘
Ask about your claims ▸  (opens the assistant)
```

Each row is one tap target: claim number, status chip (text + shape + colour), loss date, amount or "Not yet determined". Empty state: "You have no claims on file. If you expected one, contact the claims desk." plus the assistant.

### 5.2 Claim detail (shared pattern; sections shown depend on role)

```
‹ Back   Claim CL-26-0001231     [Repair assessed]                  [Print]
──────────────────────────────────────────────────────────────────────────────
Summary strip:  Loss 24 Oct · Intimated 25 Oct · City Pune · Garage G-166 Cashless ✔
┌───────────────────────────────────────┬────────────────────────────────────┐
│ TIMELINE                              │ ASK ABOUT THIS CLAIM               │
│ ● Loss              24 Oct 2026       │ ┌────────────────────────────────┐ │
│ ● Intimated         25 Oct 2026       │ │ How much will I get?           │ │
│ ● Surveyed          28 Oct 2026       │ └────────────────────────────────┘ │
│ ○ Approved          —                 │ Suggested: Why is it less than the │
│                                       │ garage bill?  Who approves this?   │
│ WHAT WILL BE PAID                     │ ──────────────────────────────── │
│  Parts after depreciation   ₹15,200   │ Answer … with sources ▸            │
│  Labour                      ₹2,100   │                                    │
│  Compulsory deductible      −₹1,500   │                                    │
│  Voluntary deductible       −₹2,500   │                                    │
│  Payable                    ₹12,800   │                                    │
│  [How this was worked out ▾]          │                                    │
│   each line → clause (Schedule A…) ▸  │                                    │
│                                       │                                    │
│ REPAIR ITEMS (table)                  │                                    │
│ COMPLAINTS (if any)                   │                                    │
│ STAFF ONLY: Contact (masked)          │                                    │
│ MANAGER ONLY: Flags and findings 🔒   │                                    │
└───────────────────────────────────────┴────────────────────────────────────┘
```

- The payout block is the product's signature: amount large, lines in the calculator's order, each line with its clause link; "How this was worked out" expands the full explanation.
- Staff see an **authority indicator** under the amount: "Approved by a claims manager (amount above ₹1,50,000). SOP section 5."
- A **restricted** section (manager only) is visually distinct (lock icon, tinted background, label "Restricted: managers only") so it is never mistaken for ordinary content.
- On phones the assistant becomes a full-screen sheet opened by an "Ask" button; the timeline collapses above the payout.

### 5.3 Executive and Manager: Claims queue

```
Claims                                                    [Claims executive]
[ Search claim or policy no. ] [Status ▾] [City ▾] [Garage ▾] [Dates ▾]  Clear
Showing 1–25 of 70 referred in Kolhapur                      Sort: Updated ▾
┌──────────────┬───────────┬──────────┬──────────┬──────────┬────────────────┐
│ Claim        │ Status    │ City     │ Loss     │ Amount   │ Approver       │
│ CL-26-…4170  │ ▲ Referred│ Satara   │ 12 Nov   │ ₹3,63,500│ Head of Claims │
│ …            │           │          │          │          │                │
└──────────────┴───────────┴──────────┴──────────┴──────────┴────────────────┘
                                                         ‹ 1 2 3 … ›
```

- Filters are chips that can be removed one by one; the active filters are always visible and summarised in the count line.
- Table on desktop, cards on phones. Row opens claim detail; keyboard: arrow keys move, Enter opens.
- No bulk actions exist.

### 5.4 Manager: Waiting for a manager and Summary

```
Waiting for a manager (7)                                  [Claims manager]
Oldest first ▾         ⚑ flagged only ☐
┌──────────────────────────────────────────────────────────────────────────────┐
│ CL-26-0004170  Satara   ₹3,63,500   Waiting 9 days   Approver: Head of Claims │
│ CL-26-0001594  Satara   ₹22,400     Waiting 3 days   Approver: Claims manager │
└──────────────────────────────────────────────────────────────────────────────┘
Summary
 [Status bars by status]  [Cities by count]  [Referred by age: 0–2 · 3–7 · 8+ days]
```

### 5.5 Administrator: Overview and the rest

```
Overview                                                      [Administrator]
┌──────────┬───────────┬───────────┬────────────┬─────────────────────────────┐
│ Service  │ Cost today│ Requests  │ Refused    │ Audit chain                  │
│ ● Healthy│ $0.00/5.00│ 1,204     │ 9%         │ ✔ Verified 4,380 events [Run]│
└──────────┴───────────┴───────────┴────────────┴─────────────────────────────┘
Alerts (0)        Models and prompts        Recent requests by route and role
```

- **Audit trail**: filter by type, caller hash, request id; request trace as a vertical timeline of event types, outcomes and reason codes.
- **Usage and cost**: by day, model, route and role; reported versus estimated cost; cost per answer ("not measured yet" when there is none).
- **Accounts**: table (ID, role, type, status, last sign-in); actions per row (disable or enable, reset password, end sessions); "New account" opens a form; the temporary password is shown once in a copy box with a warning.
- The workspace never shows claim content, question text or answer text; the empty-looking areas say "Not recorded by design".

## 6. Design system

| Area | Decision |
|---|---|
| Brand | LaneSure blue as the single accent (existing `#0b5cad`), neutral greys, one danger red, one success green, one amber. Logo mark "LS" tile. |
| Colour | CSS variables for light and dark; text contrast checked against both; status uses text + shape + colour |
| Type | System font stack (no web fonts, per NFR-003); scale 12/14/16/20/24/32; tabular figures for all amounts; amounts always in Indian grouping (₹1,50,000) |
| Spacing and layout | 4-pixel base unit; 12-column grid; content max width 1200; breakpoints 360, 768, 1024, 1280 |
| Components | App shell, nav, top bar, card, stat tile, table (responsive to cards), filter chip, status chip, timeline, definition list, payout breakdown, citation link, restricted panel, form field, toast, banner, dialog, empty state, skeleton loader, pagination, tabs, assistant panel |
| Icons | A small inline SVG set owned by the project (no icon font, no third party) |
| Motion | Short and subtle; respects the reduced-motion setting |
| Themes | Light, dark and follow-system; remembered per browser |
| Languages | English and Hinglish; one dictionary per language; switch in the top bar; numbers, dates and terms are not translated |

## 7. States every panel must have

| State | Behaviour |
|---|---|
| Loading | Skeleton shaped like the content; announced to screen readers |
| Empty | Plain explanation and the next useful action |
| Error | What happened in one sentence, a Retry button, and the request id for support |
| Not available | One neutral message identical for "no such claim" and "not yours" |
| Partial | The failing panel shows its error; the rest stays usable |
| Session ending | Banner with "Stay signed in"; typed text is preserved |

## 8. Microcopy rules

- Say what the screen shows and what it does not: "Phone number shows the last four digits only."
- Never reveal what a person may not see ("Not available", not "Restricted to managers", except inside the manager workspace itself where the restricted label is part of the data).
- Status words, customer-facing: Intimated → "Received"; Surveyed → "Inspected"; Assessed → "Repair assessed"; Referred → "With a claims manager"; Approved → "Approved"; Settled → "Paid"; Rejected → "Not accepted". Staff see the system word next to it.
- Errors never blame the person and never expose internals.

## 9. Accessibility and responsiveness (practice, not a conformance claim)

Semantic landmarks, one `h1` per view, labelled form controls, visible focus, full keyboard operation including the queue and dialogs, live regions for loading and errors, focus returned after dialogs, reduced-motion support, minimum touch target 44 pixels on phones.

## 10. What the mock-ups do not decide

Exact pixel values, icon drawings, and the Hinglish wording of labels (to be reviewed by a native speaker) are settled during implementation and review, not here.
