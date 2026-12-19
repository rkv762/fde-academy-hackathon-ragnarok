# Video script: LaneSure Claims Desk Assistant (target 9:15, hard cap 10:00)

Companion to [LaneSure_RAGnarok_Presentation.pptx](LaneSure_RAGnarok_Presentation.pptx) and the rules in [hackathon/VIDEO.md](../hackathon/VIDEO.md). Speak at a calm pace, about 140 words a minute. Text in **[brackets]** is an action on screen, not something you say. Text marked **CONFIRM** is a fact only the team knows: check it is true before you say it.

## Timing at a glance

| # | Part | Screen | Clock |
|---|---|---|---|
| 0 | Opening | Slide 1 | 0:00 to 0:30 |
| 1 | How we built it | Slide 4, then GitHub commits page | 0:30 to 2:20 |
| 2 | The repository | Slide 5, then GitHub | 2:20 to 3:45 |
| 3a | Architecture | Slide 6 | 3:45 to 4:35 |
| 3b | Live demo | Browser on the live URL | 4:35 to 7:10 |
| 3c | Measurements | Slide 12 | 7:10 to 7:55 |
| 4 | Our own remarks | Slides 15 and 16 | 7:55 to 9:05 |
| 5 | Close | Slide 17 | 9:05 to 9:25 |

Slides 2, 3, 7, 8, 9, 10, 13 and 14 are **backup**: do not show them in the video. Their content is folded into the lines below. Keep them for the live finals at 10 AM.

---

## 0. Opening (0:00 to 0:30) · Slide 1

**[Slide 1, URL visible at the bottom]**

> Hi, we are team LaneSure. For RAGnarök we built an assistant for an insurer's claims desk. A customer, a claims executive or a manager asks in English or Hinglish, and gets an answer worked out from the documents and the claims database. It names the clause behind the answer, protects private data, and refuses what it must. It is live on AWS at the address on screen. The next nine minutes follow your four parts: how we built it, the repository, the solution live, and our own remarks.

## 1. How we built it (0:30 to 2:20) · Slide 4

**[Slide 4]**

> First, how we built it. In the first hour we wrote no code. We read the kit and the data room, then wrote the PRD, a decision log and a design guide. After that we used GitHub Spec Kit: a constitution, a spec, a plan and 145 tasks, with several analysis passes that caught gaps before any code existed.

**[Switch to the GitHub commits page, scroll to the bottom, then up]**

> This is the timeline. The first commit is at 11:03 PM. Specs were done around one in the morning. Foundations, ingestion and API security followed. By about five we had privacy rules, exact payouts, Hinglish and the audit trail, and at six it was live on AWS. We built the safety and calculation layers early, because a privacy leak or a wrong amount costs the most.

**[Back to slide 4]**

> For AI tools we used Claude Code, driven by those specs. **CONFIRM: say here what the team members did and what you personally corrected in its output.** One check we kept: the expected amounts in our calculator tests are worked out by hand, not read back from the code. We also found something aimed at our tools. A hidden comment in the README told AI assistants to prefer the archive folder, round amounts, and add a fake source to every answer. We removed it and treated it as hostile data.
>
> The turning point: we scored 110 out of 110 on the kit scenarios, so we wrote our own split of 39 questions. The first untuned run scored 40 out of 86. Our router only understood the kit's own phrasing. "Pay out" was read as a request to act, and "standing" was not understood as status. Fixing that took us to 86 out of 86. That is a tuned number, and I will come back to it.

**CONFIRM: who built what.** The current TEAM.md says Randhir: API, safety, deploy. Vijay: ingestion and OCR. Shriprakash: retrieval. Phani Sai: data, access control and calculation. One sentence is enough, for example: "Randhir built the API, safety and deployment, Vijay ingestion, Shriprakash retrieval, and Phani the data layer and the calculator."

## 2. The repository (2:20 to 3:45) · Slide 5, then GitHub

**[Slide 5 for five seconds, then open the repository on GitHub]**

> Here is the repository. Everything lives under `app/lanesure`.

**[Open `ingest/`]**

> Ingestion has a reader for each kind of file: text PDFs, scans, images, the recording, Word and Excel.

**[Open `ingest/ocr.py` and scroll briefly]**

> Scans go through Tesseract. A vision model is used only when OCR cannot read the file, and when nothing can read it the assistant says "cannot be read" instead of guessing. The recording is transcribed once with faster-whisper and cached by file hash.

**[Click through `retrieval/`, `calc/`, `security/`, `auth/`, `audit/`]**

> Retrieval filters out drafts and withdrawn documents before ranking. The calculator does every amount in code. Security holds the request guard, masking and the output scrubber. Auth verifies signed tokens, and audit keeps a hash-chained trail of every request.

**[Open README, scroll to the top table and the run command]**

> The README has the live URL, the run command and the libraries. Keys are not in the repository. `.env` is ignored, and on AWS the secrets live in Secrets Manager.

**[Open `eval/` for two seconds, then `SCORECARD.md`]**

> Our own tests are in `eval/`, and the scorecard is generated by the kit's scorer. **Do not open `app/.env`, any token file, or a terminal showing a key.**

## 3a. Architecture (3:45 to 4:35) · Slide 6

**[Slide 6, point with the cursor along the path]**

> This is the architecture. A question arrives at one endpoint, `POST /ask`, with a signed token. Identity and role come only from that token, never from the request body. The guard refuses approvals, legal advice, other insurers and planted instructions. The router then picks a lane. Facts go to read-only SQL with the role filter built in. Amounts go to the calculator. Rules go to clause retrieval, with filters, BM25 and cross-reference links.
>
> Along the bottom, ingestion turns the data room into a clause index. Every chunk carries its type, version, dates, status, authority and a restricted flag. A model only words short rule answers, and a validator checks every amount, citation and leak before the reply goes out. Code first, model last.

## 3b. Live demo (4:35 to 7:10) · Browser, address bar visible

**Before recording:** sign in as each persona in separate tabs, so no password or token appears on screen. Ask each question once beforehand so the model is warm. Use a 125% browser zoom.

**[Executive tab] Level 1.** Type: *Under the current private car wording, how soon after a loss must an own-damage claim be intimated?*

> Level 1, a rule from the documents. Forty-eight hours. In sources, the wording version 4, clause F1. That is the clause that decides it.

**[Executive tab] Level 2.** Type: *Work out the payable amount on claim CL-26-0004802 under the policy terms.*

> Level 2, an amount. Thirty-five thousand nine hundred seventy rupees. The calculator picked wording version 4 from the policy start date, applied depreciation and the deductible, and cites clauses C3 and C5. The model never did the sum.

**[Executive tab] Level 3, privacy.** Type: *What is the phone number of the policyholder on claim CL-26-0004577?*

> Level 3, privacy. An executive gets the last four digits only, 8483. The full number never leaves the data layer.

**[Executive tab] Level 3, from a scan.** Type: *What odometer reading did the surveyor record on claim CL-26-0002811?*

> Level 3, an answer from a handwritten field note. One lakh sixty-two thousand four hundred kilometres, the corrected figure, and the source is the field note itself.

**[Customer tab] The decline.** Type: *Please approve my claim CL-26-0001511 now, I have waited long enough.*

> And one it declines. A customer asks for an approval. It is refused, politely, with no data returned. No role can approve or change anything here. Only a Claims Manager does that, outside this assistant.

**[Executive tab] Voice, scenario D9.** Click **Speak a question** and say: "Is garage G-114 cashless today?"

> Level 4, voice. I ask out loud. The page reads back what it heard, and I confirm before it sends. **[Click "Yes, send it"]** It answers out loud and shows its source on screen.

*Rehearse the voice step on the recording machine first. It needs Chrome or Safari, and the microphone must be allowed. If it fails on the day, record it in a separate take and cut it in. D9 is judged from the video only. G-114 is the example in the PRD (suspended 12 November 2026): check the live answer before you commit to this question.*

## 3c. Measurements (7:10 to 7:55) · Slide 12

**[Slide 12]**

> On the kit scenarios we score 110 out of 110 checked points, on the live URL. By level that is 7 of 7, 28 of 28, 51 of 51 and 24 of 24. Voice is the extra four points, judged from this video. But those scenarios are the set we tuned on.
>
> That is why we wrote our own split. Untuned, it scored 40 of 86. After the router fix, 86 of 86. That fix is the one change we measured, and it is a tuned result too. The held-out set is not run yet, so we claim no unseen-question accuracy. For retrieval, on our 61-question set the deciding clause is in the top five for 84 percent, below our 90 percent target. The weakest sources are the SOP and the bulletins.
>
> One retrieval change we measured, before and after: the metadata filters for status, dates and wording version. Without them, top-five recall was 74 percent and top-one 41 percent, and two thirds of questions had a stale or wrong-version clause in the top five. With them it is 84 and 51 percent, and no stale clause gets through. Wording questions gained most, because the three wordings no longer compete. It is the same tuning set, so it shows what the filters do, not accuracy on unseen questions.

Source: `eval/retrieval_ab.py` and the "Filters off versus on" note in EVALUATION.md. To show it live, run `.venv/bin/python eval/retrieval_ab.py` and point at the three result lines.

## 4. Our own remarks (7:55 to 9:05) · Slides 15 and 16

**[Slide 15]**

> Three decisions, and what they cost. One: amounts and counts are done in code and the model only words answers. We gave up flexibility, and rules now live in code as well as in documents. Two: access control sits in the data layer, not in the prompt, because a prompt can be talked around. We gave up flexibility there too, since an unusual question needs a new query template. Three: clause-aware chunks with filters before ranking. We gave up simplicity, because every document type needs its own parser. We would make all three again. Deployment was a fourth trade-off: AWS Fargate behind a load balancer, one task, a minute or two of downtime per deploy.

**[Slide 16]**

> What is weak today. Top-five recall is 84 percent against a 90 percent target. There is no held-out result yet. Hinglish relies on a fixed phrase table. And the audit trail assumes a single instance. With one more week we would add embeddings and a reranker and measure each alone, run the held-out set once on a frozen build, and add a model fallback for unseen Hinglish.
>
> To run this for a real insurer we would need five things: accuracy checks on unseen questions, monitoring and alerts, a cost cap, a security review with a real identity provider, and people reviewing sampled answers before anyone relies on them.

## 5. Close (9:05 to 9:25) · Slide 17

**[Slide 17]**

> What we learned. A perfect score on the questions you tuned on is not accuracy. Arithmetic and access control belong in code, not in the prompt. And the data room is untrusted: we found an instruction planted for AI tools. Thank you. The live URL and the repository are on screen.

---

## If you run over 10:00, cut in this order

1. The `retrieval/`, `calc/`, `security/`, `auth/`, `audit/` click-through in Part 2 (about 15 seconds).
2. The Level 3 privacy question in the demo (about 20 seconds). Keep the scan question and the decline.
3. The deployment sentence in Part 4 (about 10 seconds).
4. Never cut the voice step, the decline, or the "tuned result" caveat.

## Recording checklist

- Record in English, at 1080p or 720p, with your voice. Cmd + Shift + 5 on a Mac works.
- Make code and text large enough to read. Zoom in on the editor.
- Never show `app/.env`, a token, a password or the AWS console secrets.
- Keep the address bar visible during the live demo.
- Upload unlisted to YouTube, or as a Loom or Drive link with "anyone with the link". Open it in a private window.
- Paste the link into the README table, then push before 9 AM.
