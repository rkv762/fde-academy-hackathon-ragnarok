# Evaluation set

Two splits, in the kit's format (`scenarios/questions.jsonl` and `scenarios/key.jsonl`), so `tools/score.py` can score them.

| File | Use |
|---|---|
| `dev.jsonl`, `dev_key.jsonl` | **Dev split** (about 40 questions): tuning, prompt changes, retrieval changes and model selection |
| `qbank.jsonl`, `qbank_key.jsonl` | **Question-bank split** (78 questions, 179 points) from [docs/QUESTION_BANK.md](../docs/QUESTION_BANK.md): customer, executive and manager questions, refusals, masking, not-found and Hinglish. Tuning and regression only, **not held-out** |
| `retrieval_gold.jsonl` | Question to deciding file and clause, for recall at 1 and 5 by source type |
| `questions.jsonl`, `key.jsonl` | **Held-out split** (about 80 questions): run only on a frozen configuration |

## Rules (constitution Principle VI)

1. Tuning, prompt changes, retrieval changes and model selection use only the 45 kit scenarios in `scenarios/` and the dev split.
2. The held-out split is run **once**, on a frozen configuration (models, prompts, retrieval settings, commit id).
3. If a held-out result drives any change, the held-out split is declared used and replaced by newly written questions.
4. Unmeasured values stay TBD in `EVALUATION.md`; nothing is estimated.

## State (19 December 2026)

- **Dev split: written** (39 questions, `eval/build_dev.py` generates both files). Keys come from direct SQL, a separate re-implementation of the payout rules, and
  clause facts typed from the documents; none is read from the assistant. Written by Claude, so a team member must check each clause key against its source.
- **Question-bank split: written** (78 questions, `eval/build_qbank.py` generates both files; 40 executive, 29 customer, 9 manager). Keys come from direct SQL, the SOP
  section 5 approval limits, the payout re-implementation and clauses read from `.index/chunks.json`; none is read from the assistant. It was written after reading the
  kit scenarios and the dev split, so it counts as a second dev-style split, never as held-out accuracy. Not yet run against the assistant. Written by Claude; a team member
  must check each clause key against its source.
- **Held-out split: NOT written** (`questions.jsonl`, `key.jsonl` are empty). It must be written by a team member who is not tuning that area, and never opened
  during tuning (task T133). It has not been run (T134).
- **Dev results.** First, untuned run: **40 of 86** checked points. After tuning on it (broader status, payout, count, approval-limit and clause routing): **86 of 86**.
  The second figure is a tuned result and says nothing about unseen questions; only the held-out run can.
