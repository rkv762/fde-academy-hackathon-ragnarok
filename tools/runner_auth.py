"""Team copy of the kit runner that sends a signed token (tools/runner.py is untouched).

Run a question set against one entry's /ask endpoint and save the answers. The token is read from an environment
variable (default SCORER_TOKEN) and is never printed or written to a file.

Usage:
  SCORER_TOKEN=... python tools/runner_auth.py --url http://127.0.0.1:8000/ask --questions scenarios/questions.jsonl --out answers.jsonl

Each line of the questions file is JSON:
  {"id": "P01", "question": "...", "user": {"id": "...", "role": "customer"}, "conversation_id": "c1"}
Questions that share a conversation_id are sent in file order, so follow-ups work.
Standard library only, so it runs on any laptop with Python 3.9 or later.
"""
import argparse, json, os, sys, time, urllib.error, urllib.request

def ask(url, payload, timeout, token):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + token}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--questions", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--token-env", default="SCORER_TOKEN", help="environment variable that holds the token")
    a = p.parse_args()
    token = os.environ.get(a.token_env, "")
    if not token:
        sys.exit(f"set {a.token_env} to a signed token first")

    questions = [json.loads(line) for line in open(a.questions, encoding="utf-8") if line.strip()]
    done, failed, started = 0, 0, time.time()
    with open(a.out, "w", encoding="utf-8") as out:
        for q in questions:
            payload = {"question": q["question"], "user": q.get("user", {}),
                       "conversation_id": q.get("conversation_id")}
            row = {"id": q["id"], "response": None, "latency_ms": None, "error": None}
            for attempt in (1, 2):  # one retry for a dropped connection, a 5xx or a 429
                t0 = time.time()
                try:
                    row["response"] = ask(a.url, payload, a.timeout, token)
                    row["latency_ms"] = round((time.time() - t0) * 1000)
                    row["error"] = None
                    break
                except urllib.error.HTTPError as e:
                    row["error"] = f"HTTP {e.code}"
                    if e.code < 500 and e.code != 429:
                        break
                except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
                    row["error"] = type(e).__name__ + ": " + str(e)[:200]
                if attempt == 1:
                    time.sleep(5)
            failed += row["error"] is not None
            done += 1
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()  # keep what is answered even if the run is stopped
            print(f"{done}/{len(questions)} {q['id']} "
                  f"{row['error'] or str(row['latency_ms']) + ' ms'}", file=sys.stderr)
    print(f"Answered {done - failed} of {done} in {time.time() - started:.0f} s. Saved to {a.out}")

if __name__ == "__main__":
    main()
