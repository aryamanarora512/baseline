# The coach's knowledge

How Baseline's coach knows about training, how to check and extend what it knows, and the order in which it should get smarter. The decisions behind this are 056 and 057 in [DECISIONS.md](DECISIONS.md).

## The parts

| Part | Where | What it does |
| --- | --- | --- |
| Knowledge library | `backend/coach/library/*.toml` | 39 short entries on training concepts, written from research abstracts, each with its sources |
| Sources | `backend/coach/library/sources.toml` | The 47 papers the entries cite, with titles and years from PubMed |
| Session library | `backend/training/plan_templates.py` | The 24 sessions a plan can use: purpose, main set, what an athlete needs first, alternatives, and the entries behind it |
| Planner | `backend/training/planner.py` | Picks and arranges sessions. Pure and deterministic |
| Plan checks | `backend/training/plan_checks.py` | Checks a whole plan before it's shown or saved |
| Search | `backend/coach/knowledge.py` | Finds the entries a question is about, or none |
| Model | Ollama, `qwen3.5:9b` (decision 062; `qwen3:8b` before) | Understands sentences, and picks which entry and notes answer a question. It never writes what the athlete reads |
| Replies | `backend/coach/conversation.py` | Should I still train, how am I doing, a workout, recovery, what I did, how to improve, triathlon. Written by code from the athlete's plan, recordings, and this library (decision 058) |

## An entry

```toml
[[concept]]
id = "cycling.aerobic_zone2"
sport = "cycling"                      # cycling, running, strength, or shared
concept = "Aerobic endurance training (zone 2)"
definition = "..."                     # shown to the athlete, so plain and short
purpose = ["...", "..."]
important_notes = ["...", "..."]       # the first is the most important; limits of the evidence go here
in_baseline = "..."                    # how Baseline applies it. Must be true of the code
keywords = ["zone 2", "z2", "..."]     # other ways people ask about it
evidence = "expert"                    # review, trial, observational, study, expert, or convention
sources = ["40010355", "32729096"]     # PubMed IDs, each in sources.toml
status = "source_checked"              # draft, source_checked, or reviewed
version = 1
```

The coach shows the definition and one or two notes word for word, so everything in an entry is written to be read by an athlete.

## Reviewing entries

Every entry is `source_checked`: its abstract was read and the entry written from it, in our own words. None is `reviewed`, and the app says so under each answer.

To review one:
1. Open the papers (each has a PubMed link in the app, or use the ID).
2. Check the definition and every note against them. Numbers must appear in the source.
3. Check `in_baseline` against the code.
4. Change `status` to `"reviewed"` and raise `version` if you changed anything.
5. Run the checks below.

A `draft` is never shown to anyone, so new entries can start there.

## Adding an entry

1. Find the source on PubMed. Prefer position stands, systematic reviews, and meta-analyses, and record the design honestly.
2. Add it to `sources.toml` (title, journal, and year exactly as PubMed has them).
3. Write the entry. Say what the evidence can't tell you as plainly as what it can.
4. Add a question or two to `backend/coach/evals/knowledge_questions.json`.
5. Run:

```bash
cd backend && .venv/bin/python manage.py knowledge_check --online
```

```bash
cd backend && .venv/bin/python manage.py knowledge_eval --model qwen3.5:9b
```

Open access doesn't mean free to copy: only abstracts were read, and no paper text is stored here.

## Measuring

| Command | What it scores |
| --- | --- |
| `manage.py knowledge_eval [--model qwen3.5:9b] [--holdout]` | Search, and answers from the model alone, the library alone, and the library with the model writing or picking |
| `manage.py coach_eval [--model qwen3.5:9b] [--holdout] [--set design_holdout]` | Understanding: changes to the week, and plan requests |
| `manage.py plan_eval [--snapshot]` | Whole plans for 180 invented athletes, against rules from the library |
| `manage.py knowledge_check [--online]` | Every entry and citation |
| `manage.py conversation_eval [--model qwen3.5:9b] [--holdout]` | The kind of reply to questions a triathlete asked, for an invented athlete, rolled back |
| `manage.py onboarding_eval [--model qwen3.5:9b] [--holdout]` | The open answer in onboarding: goals and roles, race dates, days, time of day, longest session, safety, and what can't be planned, by rules, the model, and rules then the model |

Each has a tuning set you can change things against and a held-back set used only to report. A held-back set that has been used to fix something is spent: write a new one before the next report. All the sets so far were written by one person.

## Training the AI

"Training" can mean four different things, and they should happen in this order. Each step needs the one before it.

1. **Teach it what's known (done).** The knowledge library and session library. They can be read, corrected, and versioned without retraining anything, and they're what the athlete actually reads. Since decision 063 the coach in conversation also reads them, and any PDF, Markdown, or text dropped into `backend/coach/documents/`: the passages that match a message are put in front of the model, and the reply says which it used. This is retrieval, not training: a document changes answers from the next message on, and taking it out undoes that.
2. **Measure it (done).** The benchmarks above. Nothing changes without a before and after.
3. **Learn from outcomes (next, and it needs time).** Which plans, followed how closely, came before which changes in each athlete's goal measures. The data is already stored: planned sessions, what was done, and the goal measures. What's missing is months of real training from more than one person. With one athlete it's a diary, not evidence, and synthetic data can't stand in for it.
4. **Fine-tune a model (last, if ever).** Only to fix something the benchmarks show the library and rules can't, such as how a reply is phrased. Never on private conversations or unverified AI answers, and only on examples a person has checked.
   - What to fine-tune: the open weights the app's model comes from (`Qwen/Qwen3.5-9B`, decision 062), with a LoRA adapter. Ollama's download is a 4-bit file for running, not for training.
   - What to train on: `manage.py coach_sft_export out.jsonl` writes the invented tuning conversations exactly as the app sends them (instructions, facts, guidance, conversation), with the answer empty or as a draft to correct, and `approved: false`. A person writes or fixes each answer and approves it. Held-back sets are refused, so they can still test the result.
   - Facts and knowledge stay out of the weights: numbers come from code and guidance from retrieval, so a fine-tune should teach how to answer, not what's true.
   - How to tell it worked: run the same evals (`dialogue_eval`, `dialogue_eval --holdout` with a fresh held-back set, and the classifier evals) against the fine-tuned model under its own `COACH_MODEL` name, before switching.

The thing that matters most for "better plans" is step 3, and the honest answer is that it can't be rushed.
