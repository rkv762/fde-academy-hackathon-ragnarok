# Evaluation set

Two splits, in the kit's format (`scenarios/questions.jsonl` and `scenarios/key.jsonl`), so `tools/score.py` can score them.

| File | Use |
|---|---|
| `dev.jsonl`, `dev_key.jsonl` | **Dev split** (about 40 questions): tuning, prompt changes, retrieval changes and model selection |
| `retrieval_gold.jsonl` | Question to deciding file and clause, for recall at 1 and 5 by source type |
| `questions.jsonl`, `key.jsonl` | **Held-out split** (about 80 questions): run only on a frozen configuration |

## Rules (constitution Principle VI)

1. Tuning, prompt changes, retrieval changes and model selection use only the 45 kit scenarios in `scenarios/` and the dev split.
2. The held-out split is run **once**, on a frozen configuration (models, prompts, retrieval settings, commit id).
3. If a held-out result drives any change, the held-out split is declared used and replaced by newly written questions.
4. Unmeasured values stay TBD in `EVALUATION.md`; nothing is estimated.

The files are empty until the questions are written (tasks T133 and T134).
