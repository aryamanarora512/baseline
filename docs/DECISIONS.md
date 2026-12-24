# Engineering decision log

Each entry records what we chose, why, and what would make us change it. Newest first.

---

### 062 · The coach's model is Qwen 3.5 9B
**Chose (athlete's request, 20 Nov 2026):** `qwen3.5:9b` on Ollama instead of `qwen3:8b`, for both reading sentences and writing replies. The athlete plans to fine-tune it later.
- **What it is:** 9.0B parameters, Q4_K_M, Apache 2.0. Ollama ships it with an image encoder, so it's 6.6 GB on disk against 5.2 GB. Ollama 0.40 handles its chat format and turns thinking off when asked.
- **Settings:**
  - Replies use Qwen's non-thinking sampling (temperature 0.7, top_p 0.8, top_k 20, presence penalty 1.5).
  - Reading a sentence stays greedy, with the presence penalty set to 0 explicitly, because Qwen 3.5's Ollama defaults would otherwise add one.
  - The context went from 8,192 to 12,288 tokens for the retrieved guidance.
- **Measured, same day, same code, same checks:**

| | `qwen3.5:9b` | `qwen3:8b` |
| --- | --- | --- |
| Conversation, 10 tuning conversations × 3 | 19/30 | 18/30 |
| Conversation, 4 held-back conversations × 3 (written before tuning, run once) | **10/12** | 8/12 |
| Conversation, median / slowest reply | 9.9 s / 23.1 s | 8.1 s / 20.8 s |
| Changes to the week, model alone (48 sentences) | 46/48, 1 wrong change | 46/48, 2 wrong changes |
| Changes to the week, rules then model (as the app runs) | 48/48 | 48/48 |
| Library answers, model picking passages (44 + 8 off-topic) | 43/44, 8/8 declined | 43/44, 8/8 declined |
| Library answers, model writing its own sentences | 44/44 | 41/44 |
| Model alone, no library | 22/44 | 20/44 |
| Onboarding, open answer read by rules then model (32) | 31/32 | **32/32** |

  The two are close. Qwen 3.5 is ahead on the held-back conversations and on writing from the library, a little slower, and one case behind on onboarding: "a bad knee from an old ACL tear" was marked as something Baseline can't plan. That onboarding run switched between the two models, so its times aren't comparable. `onboarding_eval` now scores the summary when the coach replies with a question too (status "conversation"), as decision 061 intended; before, every such case counted as wrong. All of the sets are small and written by one person, so a difference of one or two isn't meaningful on its own.
- **What it still gets wrong (read from the saved replies):**
  - It asks for an FTP that's already recorded.
  - It sometimes leaves out supporting exercises.
  - Once it brought up "the upcoming triathlon", which the athlete never mentioned. Swims were in their log.
  - "Is this goal realistic?" got questions about baseline numbers, but not which goal they meant.
- **`conversation_eval` with a model is now 11/30 for both models.** That's not a regression: it scores which fixed handler a question reaches, and since decision 061 those questions are answered in conversation. Rules alone still score 28/30. One real change shows there: "What should I eat before a long ride?" used to be declined as outside the library, and the model now answers it from general knowledge.
- **Fine-tuning later:** train the open weights (`Qwen/Qwen3.5-9B`), not Ollama's 4-bit file, then serve the result under its own `COACH_MODEL` name and run the same evals before switching. `manage.py coach_sft_export` writes the tuning conversations exactly as the app sends them, for a person to answer; held-back sets are refused (docs/COACH_KNOWLEDGE.md).
- **Revisit:** if it's too slow on the machine that will host it, or once a fine-tune beats it on the held-back set.

### 063 · The coach reads before it answers: retrieval from the library and your documents, and numbers worked out for lifts and FTP
**Chose (athlete's request, 20 Nov 2026):** "If I ask how to train to improve my squat and cycling FTP, it should work out what exercises, rep ranges and weights to use, after asking my current numbers, then tell me how to improve FTP", and "if I can drop in PDF documents to train the model, that would be great". The guidance from the earlier writeup wasn't showing in answers.

**Why it wasn't showing (traced):** the coach in conversation (`coach/dialogue.py`, decision 061) was never given the library. The library only answered definition questions through its own path (decision 056). And a sentence with a number that wasn't in the facts was removed, so "3 sets of 4–6 at 92.5 kg" or "sweet spot at 220–232 W" could never survive: there was nothing to ground them in.

**How it works now:**
- **Retrieval** (`coach/retrieval.py`): the library entries, and passages from the coach's documents, that match the message go in front of the model as quoted reference material, never as instructions. A question about two things ("my squat and my cycling FTP") is searched part by part, so one topic can't crowd out the other; a message about one thing isn't split. Guidance needs to match at least 45% of what the message is about, because a loose match pulled replies off topic (a deload entry for "is this goal realistic?"). A follow-up like "I squat 100 kg for 5" also gets the guidance for the question it answers. Numbers in the guidance count as grounded. The reply says which pieces it used, only ids it was given are kept, and the app shows them under the reply: papers link to PubMed, document pages say where they're from and that they aren't reviewed.
- **Your documents** (`coach/documents.py`): drop PDFs, `.md`, or `.txt` into `backend/coach/documents/`. Each file is read once into passages of a few sentences, each with its page, with running headers, footers, and page numbers removed. An index file keeps them by content hash, and every message checks the folder's listing, so a new file is used from the next message, and a removed one is gone. Search is the library's own keyword ranking (BM25) and word handling, with word rarity judged across the library too, so a folder of one file still works. The folder is kept out of git, because books and papers may be copyrighted. `manage.py coach_documents` lists what was read and what couldn't be (a scanned PDF has no text), and tries a search.
- **Numbers worked out by code** (`coach/training_math.py`), from what the athlete said, their log, or their saved FTP, using rules the planner already uses:
  - **Lifts:** "I squat 100 kg for 5" gives an estimated max of 117.5 kg (Epley, as the app already uses), then sets of 4–6 at 92.5–97.5 kg and 6–8 at 87.5–92.5 kg, leaving about 2 reps in reserve as Baseline's lifts do.
  - **Progression:** Baseline's own double progression (+5 kg for lower-body lifts).
  - **Supporting exercises:** what Baseline's gym sessions pair the lift with (split squat, Romanian deadlift).
  - **FTP:** the planner's zones in watts with their percentages, and how its sweet-spot, threshold, and 4 × 4 sessions grow, with who each one suits.
  - **Missing or unclear numbers:** a missing number becomes a fact that says so, so the model asks instead of guessing. A weight with no reps or unit is flagged the same way.
- **Instructions** (`config/dialogue.md`):
  - answer every part, and coach the method: exercises and why, sets, reps, effort, frequency, progression;
  - weights and watts only from the facts;
  - ask only for numbers about what was asked;
  - keep the guidance's conditions, and never call a method proven or the best.
- **New per-sentence checks:** calling a method proven, the best, or guaranteed (the library says sweet spot is only a convention, and the model called it "the most proven method"); bold markdown removed; list lines kept when a sentence is taken out.
- **Mid-conversation routing:** a message the rules can't place, while a conversation is going, is an answer to the coach. It goes straight to the reply instead of first asking the model what it is.

**Why retrieval, not training, for documents:** a fine-tune can't cite where an answer came from, can't be undone by deleting a file, and blurs facts. Retrieval keeps every source checkable, and the model only has to read. Fine-tuning stays the last step, for how the coach talks (docs/COACH_KNOWLEDGE.md).

**Embeddings weren't added:** keyword search finds the right entries for the messages measured here, and an embedding model is a new download (none is approved). The retriever is one function, so embeddings can be added beside BM25 if documents with different wording than the questions start missing.

**Measured:**
- **The athlete's example, in the app (simulator, throwaway account, deleted after):** "I want to improve my squat and my cycling FTP" → the coach asked for a recent squat set and the FTP, and said what it would build from them. "I squat 100 kg for 5 and my FTP is 250" → estimated max 117.5 kg, sets of 4–6 at 92.5–97.5 kg, split squats and Romanian deadlifts, sweet spot at 220–232 W from 2 × 8 minutes, easy rides at 140–188 W, and no lifting the day before a hard ride. Every number there came from `training_math`.
- **Live, `dialogue_eval` (Qwen 3.5 9B):**
  - The three new conversations (asking first, using the numbers, using a saved FTP) passed 5 of 9 runs on the tuning set.
  - The held-back set passed 10 of 12: a bench press with a faster 10k, a deadlift with numbers, sweet-spot sessions from a stated FTP, and squats for cycling.
  - Every reply that had guidance cited at least one piece (21 of 21).
- **Failures that are the checker, not the reply:** a request written across three sentences counts as three questions, and "schedule squats away from Friday's ride" isn't on the list of words for timing. These were left as they are, so both models are measured the same way.
- **No "before" reply was recorded for the squat-and-FTP question.** The cause above was traced in the code, not measured.
- **Mocked tests:** 577 backend tests and 104 iOS tests pass. The PDF test is skipped until `pypdf` is installed.

**Not done:**
- PDFs need the `pypdf` package. Installing it was blocked in this session, so PDF reading is tested only by a test that runs once it's installed; text and Markdown work now.
- No real documents have been tried yet: only invented ones in `coach/tests/documents/`.
- **Looked at, not tuned on:** while checking the topic split, I printed what retrieval finds for the held-back messages (not the model's replies). Nothing was changed because of it.

### 065 · A Mac app with the whole server inside, given away as a DMG
**Chose (athlete's request, 24 Dec 2026):** "download a DMG from the internet to add to my Mac and use it", like RapidRAW, with everything else the same and the algorithms as the reason to download it. The iPhone app can't do that alone, because it only draws what the server works out, and that server runs on one development Mac.

**How it works:**
- **The same screens.** The iPhone's SwiftUI code is built for the Mac with Catalyst, in a phone-shaped window. No screen was redesigned. What only a Mac needs is in the menu bar or `ios/Baseline/Mac/`.
- **The same algorithms.** The Django server comes along, with a redistributable Python (python-build-standalone 3.13), in the app's Resources. 82 MB installed, a 23 MB download. Nothing was rewritten in Swift, so there's still one implementation of every number.
- **Private to the Mac.** The app opens a listening socket on 127.0.0.1 and hands it to the server, so there's no port to collide with and nothing outside the Mac can connect. The server holds a pipe from the app and stops when the app goes, even on a force-quit (checked).
- **Its data** is in `~/Library/Application Support/Baseline`, readable by that Mac user only: the database, a key made on first launch, the token, measurements, and the coach's documents. Before an update changes the database, a copy is kept.
- **A sample athlete.** With no training there's nothing for the algorithms to show, so the menu bar offers a year of invented training in an account of its own, imported through the ordinary path. The name says sample, every activity is called "Synthetic …", and the endpoint behind it exists only in the Mac app and answers only the app that started the server.

**Garmin's SDK isn't in it.** Its licence (section 2c) forbids passing it to others, which decision 015 already flagged. The licence does allow using the FIT protocol in your own software, so `training/fit_format.py` reads and writes the five messages Baseline uses, from the published protocol. The server still uses the SDK (015 stands); tests hold the two to identical results. Two differences: a device is named by its maker alone, and heart rate stored separately by some chest straps isn't merged. It also reads compressed timestamps, which the SDK's Python version refuses. This is my reading of the licence, not a lawyer's.

**What changed because it's a Mac, not a phone:**
- Sentences about where data lives say "this Mac" (`ThisDevice`).
- The token is in a file beside the database rather than the Keychain, which would ask again after every update of an app without a paid signature, and would protect nothing that isn't already in that folder.
- "Forgot password" opens the reset page in the browser, because there's no email: the accounts exist only on that Mac.

**Found by running it, and fixed:**
- The coach, the approve-a-change sheet, and the schedule sheet crashed on a Mac. Screens opened with no NavigationStack lose the shared session there. It's now passed by hand, and the crash was reproduced with and without the fix.
- The "Speak replies" switch drew as a "not allowed" sign, because a system control was behind the header's blur shader. The cause isn't specific to the Mac, so the iPhone very likely showed it too, but that wasn't checked.
- The tab bar was cut off at the bottom of the window.

**Not done:**
- **Notarising.** It needs Apple's paid programme ($99 a year). Until then each person allows the app once in System Settings, and the README says so. The build script has the signing path, not yet run.
- **Intel Macs.** Only Apple silicon is built.
- **Not tested:** macOS 14 and 15, push-to-talk on a Mac, and PDF documents (`pypdf` still isn't installed, 063).

**Revisit:** if people use it, notarise it and add update checks.

### 064 · Setup asks one thing at a time, in the middle of the screen
**Chose (athlete's request, 20 Nov 2026):** the first-run conversation no longer scrolls like a chat. One moment fills the screen: the lamp, the coach's question or reply, and the answers to tap, centred. Answering fades it out and the next one in. The text box stays at the bottom throughout, so typing still works at every step (decision 061).
**How it works:** the transcript is still kept (`lines`), because Back, "change this answer", and the conversation sent with each reply depend on it. Only the view changed: it shows the coach's latest line, keyed by that line's id, so a new line is a new moment. The old one fades out in `Motion.quick` while the new one waits 0.14 s and fades in over `Motion.standard`, with a 10-point drift; with Reduce Motion it only fades. Long content (a reply with a method in it, or what was heard) scrolls inside the same space and reads from the left; short questions are centred. What the athlete just said sits small above a reply, tappable to change it. VoiceOver announces each new question.
**Added:** Back, top left, returns to the last question answered (the transcript's rewind, which already existed). The coach's welcome shows with the first question. Chip rows can be centred (`FlowLayout(centered:)`); rows with a description stay full width, so they line up.
**Kept on purpose:** motion only follows a tap or a reply arriving (docs/DESIGN.md), no progress bar (the number of questions changes with the answers, so a bar would jump), and "Use forms instead".
**Checked:** on the iPhone 17 Pro simulator with a throwaway account, through name, age, sports, experience, sessions, days, time, equipment, the open answer, and the coach's reply; Back from a later question; 104 iOS tests.

### 061 · The coach talks: the model writes replies from facts code works out
**Chose (athlete's request, 19 Nov 2026):** when someone talks to the coach rather than giving it a command, the model writes the reply. Code still works out every fact, and code still checks every reply.
- **The trigger:** "I want to train for a sub-4:30 Ironman bike split and a 2:50 marathon split" got "You've got more than one goal. Which matters most right now?" with two buttons.

**Why it happened (traced through the code):**
- **Routing:** rules ran first and sent talk to fixed handlers. A goal sentence became a plan draft. "Don't want to miss tomorrow's intervals" read as blocking a day. "Talk through whether this is realistic" matched a library entry. (`understanding.py`, `service.py`)
- **The model only sorted messages:** it chose one of a fixed list of intents, with no "just talk" among them. Code wrote every sentence (056, 058), so nothing could explain how two targets interact.
- **No memory:** the app sent one message at a time and the server kept none, so a follow-up had no context.
- **Onboarding split race legs:** `onboarding.py` asked "which matters most" whenever two goals had no stated favourite, even for legs of one race. The app then showed only buttons, with no text box.
- **Not the cause:**
  - The prompt.
  - The model files: qwen3:8b, Q4_K_M, the correct chat template.
  - Cut-off replies: replies were code templates.

**How:**
- **Routing:**
  - Safety rules still come first.
  - Plain commands still go to rules ("I can't train Saturday" becomes a proposal, with no model call).
  - Anything conversational (`understanding.is_conversational`) goes to `coach/dialogue.py`.
- **Facts come from code:**
  - The athlete's plan, recent training, FTP, setup and Baseline's limits.
  - `race_math.py` works out targets: 4:30 over 180.2 km is 40.0 km/h, and a 2:50 marathon is 4:02 per km.
  - It marks legs of one triathlon as one race and keeps past results ("I ran a 3:05 last spring") apart from targets.
  - It flags a time with no unit (4:34) as ambiguous.
  - It quotes back what the athlete already said about dates.
- **History:** the app sends the last 10 turns with each message. The server reads them for that reply and stores nothing.
- **Checks after the model writes:**
  - Every number must appear in the facts or the conversation.
  - Code looks for known failures: asking the athlete to pick between race legs, judging an ambiguous number, praising pushing through exhaustion, calling a target doable without grounds, re-asking a date.
  - A failed reply is written once more, with notes. Sentences that still break a rule are removed. Empty openers ("Got it") are taken off.
- **Actions:**
  - Talking changes nothing.
  - A wanted change to this week goes through the existing rules and becomes a proposal to approve.
  - Talking about a goal offers "Build me a plan", but builds nothing unless the athlete asks for a plan.
- **Onboarding:**
  - Race legs become one objective. The card says which leads and why.
  - A stated priority wins.
  - "Which leads?" can be answered in words or with "Both equally".
  - The coach may answer and ask up to two rounds of questions. "Show me what you heard" skips them.
  - The summary has a text box for corrections.
- **Without the model:** the old rules answer. A conversational change request gets an honest "needs the model" reply instead of a guessed proposal.

**What this changes from 056 and 058:** those kept the model away from writing, because it invented numbers. It still can't: a number with no source is removed. Library answers, reports, workouts and proposals are unchanged and still written by code.

**Measured (all on 19 Nov 2026):**
- **Mocked Django tests:** 549 pass with the model unreachable. They cover routing, state, grounding, the checks, history validation, and no plan or proposal from talk.
- **iOS tests:** 103 pass, including history encoding and the new conversation status.
- **Live replies (`manage.py dialogue_eval --runs 3`, qwen3:8b, 7 conversations × 3):**
  - 15 of 21 passed every check. Median 4.8 s, slowest 14.1 s.
  - The checks were made request-aware and stricter during the work. Earlier runs, re-scored with today's checker: 12 of 21.
  - Thinking mode, tried once before the final fixes: 7 of 13, median 24.8 s, and it went back to asking which leg mattered more.
- **Regression runs, rules only:**
  - `conversation_eval`: 28 of 30, against 29 before. The new miss is by design: an FTP goal sentence now offers a plan instead of drafting one.
  - `onboarding_eval`: 32 of 32.
- **On the simulator, with a throwaway account (deleted after):**
  - The Ironman message gave one connected objective, the bike-to-run tradeoff, and two questions: which race and when, and current fitness.
  - The answer "Lake Placid on July 26… 3:05 marathon last spring" was used without being asked for again.
  - "Actually the run matters more" moved the plan's lead to running.

**Known limits (the model, not the plumbing):**
- qwen3:8b still sometimes:
  - calls an ambiguous pace "a good start" (the sentence is then removed, sometimes with its useful question);
  - doesn't name a month already given;
  - picks a priority for the athlete instead of asking.
- These checks are proxies, and every reply is saved in `coach/evals/results/` for reading.

**Revisit:**
- Try a stronger model when the API is hosted. That costs money, so it needs the athlete's go-ahead.
- Write a held-back set of conversations before tuning further. The seven here were tuned on.

---

### 060 · Onboarding as a conversation with the coach
**Chose (athlete's request, 15 Nov 2026):** setup becomes a conversation instead of two forms.
- **Fixed questions, asked by code:** name, age, sports, where they're starting from, sessions a week, days, weekly time, and equipment if they lift. Each has answers to tap. A typed answer is read by rules (`coach/onboarding.py`), which ask again rather than guess.
- **One open question:** "Now tell me what you're really after." `coach/open_answer.py` reads the answer into a fixed form: goals with their roles, a race date, days that are out, time of day, longest session, and what Baseline can't plan.
- **Rules first, then the model:** the rules read first and the model fills only what they left empty, the same order the coach uses.
- **Checks on everything the model fills:** each field needs the athlete's own words, copied exactly, and the words must support it.
  - A date needs its month in their words, and code works out the year, because the model put "26 April" in the past.
  - A session length must be the number they wrote.
  - "I can only train Tuesdays" can't make Tuesday a day that's out. The model did exactly that on the tuning set.
- **Safety comes from rules alone.**
- **A setup to check, not a saved one:**
  - `coach/onboarding/interpret/` returns a setup that passes the setup form's own checks, plus what was heard, with a quote behind each part.
  - Two goals and no clear favourite gets "Which matters most?"
  - Nothing is saved. The app saves what the athlete confirms through `profile/` and `training-setup/`.
  - The open answer is read once and dropped; a test checks that it's in no table afterwards.
- **Age:** it's checked on the server: under 13s are stopped, because Baseline doesn't collect a parent's consent. It's never stored there.
  - The year of birth goes to the body measurements on the phone, which already held it and never reach the server (decision 026). The measurements form opens with that year filled in, so nobody is asked twice.
  - Stage 1 briefly added `Profile.birth_year`. Migration 0006 removes it again. Keeping it would have stored the same thing twice, once on a server that doesn't need it.
- **A race date** is saved on the main goal, and the athlete is told plans don't build toward a date yet.

**Measured (`manage.py onboarding_eval`):**

| | Tuning set, 32 cases | Held back, 24 cases (run once) |
|---|---|---|
| Rules alone | 32/32 | 16/24, 2 invented |
| `qwen3:8b` alone, checked | 29/32 | 17/24, 1 invented |
| Rules, then `qwen3:8b` (chosen) | 32/32 | 18/24, 2 invented |

- The rules were written alongside the tuning cases, so 32/32 there shows fit, not skill.
- The held-back cases are the honest number. One person wrote them, the same person who wrote the rules, before any tuning.
- The order, rules then the model, was picked before the held-back run.
- The model takes about 4–5 s on the development Mac.

**What it still gets wrong (held back):**
- A cap that holds only on weekdays is taken as every day's cap.
- A busy Tuesday night removes all of Tuesday.
- "Comes first" and "matters more" aren't read as priorities, so it asks which goal matters most instead.
- Type 1 diabetes gets no safety note.
- A 10k "getting faster" next to "3 days a week" reads as further.

Everything it reads goes on the card for the athlete to correct, but these are what a new held-back set should test after fixes.

**Why:**
- The athlete wanted the opening to feel like talking to a coach: a few basic questions, then room to say anything.
- The planner still needs exact inputs. So code asks what it must know, the model reads only the open part, and every reading is shown with the words it came from before anything is saved.
- Keeping the open answer would mean storing private, often health-related writing that the plan doesn't need.

**Stage 2, the app (`Screens/Onboarding/`):**
- **A new account opens on the conversation.** "Use forms instead" switches to the old forms.
- **Questions and answers:**
  - Each question appears as the coach's line, with its answers to tap underneath.
  - The text box below takes typed answers. Return keeps the keyboard up for the next typed question.
  - Tapping one of your own earlier answers goes back to that question.
- **The open answer** is shown while the lamp works ("Reading what you wrote…"). Then comes the card of what was heard, with any safety note first.
- **Changes and saving:**
  - Tapping a part of the card saves the answers and opens the setup flow at that question.
  - "See my week" opens the setup flow at its review step.
  - Setup only counts as done once "Start this plan" succeeds. Until then, cancelling returns to the card.
- **Under 13:** the athlete can correct a typo ("That's not my age"), delete the account they just made, or log out.
- **A race date survives edits:** it's kept through the setup flow (`PlanDraft`) unless the main goal changes. A second goal also keeps being faster or further.
- **Checked on the iPhone 17 Pro simulator** with a throwaway account, which was then deleted. The model read "I want to run my first half marathon in April and keep lifting twice a week. I can't train on Mondays. My knee gets sore on long runs."
  - It found a main goal of run further, keep lifting, an event in April 2027, no Mondays, and a safety note quoting the sore knee.
  - The planner built a 4-hour week from that.
- **Fixed while checking:**
  - The rules didn't read the iPhone's curly apostrophe in "I’m".
  - "My knee gets sore" got no safety note: a body part near a pain word now counts.
  - A quote was a whole sentence where a clause says it, and the same quote was repeated under every part of a triathlon.

**Revisit:**
- Write a new held-back set before fixing the misses above.
- Choose where the model runs once the API is hosted. The athlete's iPhone can't reach the Mac's model away from home.
- Stage 2 is the app's conversation screen, and stage 3 is voice.

### 059 · One design system, motion that answers actions, and a lamp for the coach
**Chose (athlete's request, 13 Nov 2026):** a pass over every screen against the [avoid-ai-design](https://github.com/funboy322/avoid-ai-design) checklist. The rules are written down in `docs/DESIGN.md`.
- **Today:**
  - "Your day." became a line that fits the day, such as "Tempo ride today. You've got this, Aryaman." It changes to a different set of lines once the session is done.
  - The date is in sentence case.
  - Today's session no longer sits in an icon-in-a-square chip.
- **The coach** is a warm glass lamp instead of a spinning globe. It moves only when something is happening: it brightens when pressed, breathes while working, and follows your voice while listening.
- **Mark done** closes into a circle while saving, then draws a tick. Only after that does the screen move on. On Today the tick stays, and tapping it offers "Mark as not done".
- **Workout callouts** close on a tap anywhere else, and taps on another block still go to that block.
- **Shared fixes:**
  - Labels are in sentence case without letter spacing.
  - Bold is replaced by semibold, and there's no italic anywhere.
  - One page margin (20) and one card radius (12).
  - Cards have no outline. Alerts have no colored stripe; plan rows have sport dots instead of stripes.
  - Springs no longer overshoot.
  - Chart labels use Inter instead of the system font.
  - The sparkles icon is gone.
- **Cues** lost their reassurance clauses, such as "Walk breaks are fine." Saved sessions keep the old words, so the server reads them as the new ones (`CUE_WORDING`) instead of rewriting stored plans.

**Why:**
- The athlete asked for tighter details: padding, consistent weights, a lively greeting, a calmer coach button, and feedback that shows an action worked.
- The checklist names the same tells this app had: tracked all-caps eyebrows, icon chips, colored stripes, bouncy springs, two page margins, and sparkles for AI.
- Inter, the night sky, cream, and coral stay. They were the athlete's choices, and the checklist says a chosen design is the contract.

**Revisit:**
- Pace targets for runs, so run callouts can show numbers the way rides do.
- Whether the coach's line on Today should also change after Mark done.
- A second typeface for the greeting, if Inter alone feels flat at that size.

---

### 058 · The coach answers like a training partner, and code writes the words
**Chose (athlete's testing, 8 Nov 2026):** the coach now handles seven kinds of question beyond changing the week:
- "I played soccer, should I still train?"
- "How am I doing?", as a report with charts
- "Design a workout"
- "Help me recover"
- "What did I do this week?"
- "How do I improve my FTP?"
- triathlon and swimming

Each reply leads with the answer, says what the plan already does, and offers one next step. It uses the athlete's first name from Profile (`coach/conversation.py`).
**Why:** asked as a triathlete, 30 everyday questions got about 8 useful replies (my reading, not a score). "I just played soccer for 2 hours" was read as "I only have 2 hours" and answered "Nothing is planned on Saturday, so 120 minutes is plenty." "How am I doing?" got one dry line. "Design a workout" became "a new goal means a new plan."
**How:** rules, then the model as before (051), now recognise the new kinds of question. The model is only ever asked which kind it is, and for a readiness question only the day. Code writes every sentence from the athlete's plan, recordings, and the knowledge library, so a number is always one Baseline worked out (056).

The coach should seem to notice things, and it does, from real data:
- tomorrow is actually an endurance ride, not the threshold session they named
- Friday's tempo is 6 days after the basketball, so it can stay
- the longest run is slipping, so Sunday's long run is the one to protect
- a rest day is a rest day "anyway", with a 15-minute recovery routine offered

A suggested change, such as easing tomorrow or swapping in a designed workout, is a proposal through `plan_changes` like any other, checked and approved. The new `swap_session` keeps the sport and the day and says what it costs ("That makes 2 hard sessions this week instead of 1").
**The recovery routine comes from evidence:** 10 minutes of easy movement and 5 of foam rolling, a new entry (`shared.active_recovery`) from two meta-analyses. Light movement and rolling eased soreness a little; stretching didn't, so it isn't in the routine, and the app says why. Those studies measured soreness and blood markers, not the next day's training.
**Measured:** `manage.py conversation_eval` asks each question of an invented athlete inside a transaction that's rolled back, and checks the kind of reply.

| | Tuning (30) | Held back (20, written before the work, run once) |
| --- | --- | --- |
| Rules alone | 29 | 20 |
| Rules, then `qwen3:8b` | 30 | 19 |

With the model, "Is it okay to run the day after a hard ride?" was declined although the library has an answer. The understanding benchmarks didn't move: 48/48, 31/31, 13/13, 8/8. After a prompt change briefly cost one tuning sentence, a general rule restored it (only part of a day being out changes nothing).

Reading the held-back replies found four wording bugs a score can't see, all fixed since:
- a reason claiming two sessions in one day after a short night
- a stray capital mid-sentence
- silence when a requested workout was already on the plan
- "0 of 0 planned sessions"

**That set is now spent:** the next report needs a new one. Both sets were written by one person.
**Not done:**
- "yes" to an offer isn't understood. Follow-ups are chips, because nothing is remembered between messages.
- A trip of several days is cleared one day at a time, and the coach says so.
- Plans can't add a session, schedule swims, or aim at a race date. The coach says that rather than pretending.
- What counts as a big day (90 minutes, or hard effort) is a coaching convention, not a measured threshold.
- The name is whatever Profile holds. The test account is called "Test Lifter".

### 057 · Plans come from a session library, and build across a block (planner-2, templates-2)
**Chose (athlete's writeup, 7 Nov 2026):** a library of 24 sessions, each with its purpose, a main set that can grow (repeats, work, and recovery minutes), what an athlete needs before it suits them, what to use instead, and the knowledge entries it rests on (`training/plan_templates.py`). The planner picks from it by sport, goal, and experience, and every plan passes `training/plan_checks.py` before it's shown or saved, the way every edit passes `plan_changes.validate`.
**Why, from the evidence:** reading the sources showed three gaps in planner-1. Its first three weeks were identical, so nothing progressed (`lifting.progressive_overload`, `cycling.vo2_intervals`). It could plan a run far beyond anything recent, and a cohort of 5,205 runners linked a single run more than 10% past the longest of the last 30 days to more overuse injuries (`running.long_run`). And a sport kept "for maintenance" got only easy time, while the maintenance evidence says intensity is what holds fitness (`shared.endurance_maintenance`).
**What changed:** hard sessions use a smaller main set in week 1, more in week 2, and the most that fits in week 3, in the same time. Long sessions grow from 90% to full length. Runs stay within 10% of the longest recorded in the last 30 days. Maintenance gets short steady blocks for experienced athletes. Recreational athletes get tempo or sweet spot as their hard session (`shared.intensity_distribution`: pyramidal may suit them), and only experienced athletes going faster get a second, harder one. Sweet spot needs an FTP and otherwise becomes tempo, and the plan says so. A runner's or rider's lifting is heavier (4–6 reps) when strength is secondary.
**Measured:** `manage.py plan_eval` builds plans for 180 invented athletes with both planners. Hard work grows across the block: 0 of 88 → 88 of 88. Maintenance keeps intensity: 0 of 48 → 48 of 48. Runs within 10% of the recent longest: 151 of 180 → 180 of 180. The hard rules (budget, no hard days side by side, blocks that add up, a lighter last week) stay 180 of 180, and 600 random setups all pass every check. **These checks were written after reading planner-1, from the same sources, so they show the planner follows the rules we chose, not that anyone gets fitter.** Only months of real training could show that.
**Not fixed:** new athletes with three days and two goals still get one session each, so "get stronger" gets one lift a week (the evidence says two), and a new runner's 25-minute run can be shorter than a 30-minute maintenance ride. Both come from limiting new athletes to two or three sessions, which is deliberate.
**Count:** the writeup suggested about 45 templates. There are 24, because each one is reachable: the planner picks it, or it's the alternative when another doesn't suit. More would be dead weight until there are rules that use them.
**Saved plans don't change.** Old sessions keep their stored structure. An edit to an old session rebuilds it at the most that fits, as before.

### 056 · The coach learns from a reviewed library, not by training the model
**Chose (athlete's writeup, 7 Nov 2026):** a versioned knowledge library, `backend/coach/library/`, with 38 entries across cycling, running, lifting, and both. Each has a definition, its purpose, important notes including the limits of the evidence, how Baseline applies it, and its sources: 45 papers, each checked against its PubMed record (`manage.py knowledge_check --online`). Entries are TOML, not YAML as in the writeup, because Python reads TOML without adding a package. The fields are the writeup's.
**How answers work now:** keyword search (BM25) finds up to three entries. The model is shown them and picks one entry and one or two of its notes, or says none fit. The athlete reads the library's own words, with the papers one tap away. With no model, the best-matching entry answers by itself. Questions about their own plan or numbers still go where they did, and when an entry applies to their data, one line uses it, such as their zone 2 watts from their FTP.
**Why the model picks rather than writes:** that's what scored best on questions it had never seen (40 answerable, 8 off-topic, written before the fixes they led to):

| | Answers right | Off-topic declined | Median |
| --- | --- | --- | --- |
| The model alone (the coach before this) | 9 of 40 | 1 of 8 | 1.5 s |
| The library alone, no model | 36 of 40 | 4 of 8 | instant |
| The library, the model writing its own sentences | 34 of 40 | 5 of 8 | 3.3 s |
| **The library, the model picking passages** | **39 of 40** | **7 of 8** | 1.9 s |

Writing lost conditions ("Muscle confusion is a real concept" from an entry saying random variation may hurt), and the model alone was sometimes plainly wrong ("RIR stands for Rate of Perceived Exertion"). Picking also means what a person reviews is exactly what an athlete reads.
**Also measured:** the first held-back set (34 + 6) found routing problems, such as a question about soreness becoming a request to ease a session. It was used up fixing them, then a new held-back set was written before the fixes. The understanding benchmark is unchanged with the model behind the rules: 48 of 48 and 31 of 31.
**Embeddings weren't tried:** `qwen3:8b` can't produce them through Ollama, and a dedicated embedding model is a new download. Keyword search found an acceptable entry in its top three for 39 of the 40 held-back questions, so it isn't the weak point yet.
**Status:** every entry is "source_checked", meaning written from the abstract. None is "reviewed": only a person can mark that, and the app says so under every answer. Only abstracts were read, and no paper text is stored.
**Not training on conversations:** nothing an athlete says is kept for training, as agreed. Fine-tuning comes last, if ever: see [COACH_KNOWLEDGE.md](COACH_KNOWLEDGE.md#training-the-ai) for the order.
**One sentence to a plan:** "I want to improve my cycling FTP, but I only have four hours a week and I also lift twice" is now understood as goals and a weekly time. The planner builds the week, `plan_checks` checks it, and the coach says why each kind of session is there and what had to give. Nothing is saved until the athlete reviews it and taps Start. The rules read 13 of 13 tuning and 8 of 8 held-back requests; both sets are small and written by one person.
**Revisit:** a coach or sports scientist reviewing the entries; adding real outcome data before anything that could be called learning.

### 055 · Today is built around a training path, not a streak
**Chose (athlete's brief, 7 Nov 2026):** Today is now a compact focus, a flowing path across the block, the next session, and one line from the coach. It replaces the moon over the Done / Left / Block rows, which read like something covering the information, and the duplicate "Ask Baseline" field. The globe is the only way into the coach.
**Inspired by Gentler Streak, with one deliberate difference.** Its Activity Path is a fatigue-balance model (training stress balance) over about 60 days, so its height is a score. Here, height is each day's planned work (minutes × a weight for how hard it is), and rest days sit on the line. So the block's shape is the plan's real shape, and the lighter last week looks lighter. The cost is that this path can't say "you're doing too much", which Gentler's can. That would take a labelled fatigue model, and it should be added on top rather than replacing this.
**What was taken from it:** one visual instead of many metrics; rest as part of the line; the future one swipe away.
**What was left out on purpose:** points, badges, a streak count, and a mascot. A missed session is a dashed ring and the line carries on, because a plan that punishes a missed day pushes people to train when they shouldn't. Most evidence that streaks work comes from vendors, and the harms are mostly argued rather than measured, so this is a design judgement, not a proven result.
**The reward moved:** finishing a session now fills its marker, which glows, and Up Next takes over. The sky still deepens a little, but decision 049's bright day-to-night change is gone, because the brief asked for midnight throughout with fainter stars behind text.
**Recordings count:** training on a day with nothing planned fills in as "Recorded", including swims, which plans don't include.
**The coach line is about goals only:** it's built from the primary goal's own measure, or the next goal with data, in under 20 words. It no longer uses the sport overview, which could bring in advice unrelated to the goal. Tapping it opens the coach starting from that line.
**Revisit:** a way to mark illness or travel so the path pauses, which Gentler does well. And guided workouts, the biggest gap against "during training".

### 054 · Progress answers "Am I moving toward my goals?" first
**Chose (athlete's request, 5 Nov 2026):** the page opens with the training block as a row of moons, then one measure per goal with a plain verdict: improving, holding, slipping, maintained, or too early to say. The calendar, History, Analyze, and every sport chart follow. Each kind of goal gets the measure that answers it, such as pace at the same heart rate for running faster, or a lift at the same reps for maintaining.
**Why:** Baseline now knows what the athlete is trying to do, so a sport-by-sport dashboard makes them work out the answer themselves.
**Honesty:** there's no combined score. Thresholds are published in METRICS.md, too little data says so, and estimates name their method. Pace charts are flipped so up always means better, and the screen says so. Heat, hills, and sleep move these numbers too.
**Spare time is free time:** the Plan tab says "3 h 15 min planned, 4 h 15 min free", with no gauge to fill. The budget is a limit, not a target.
**Revisit:** real benchmarks, such as a 5K, once saved benchmarks exist.

### 053 · Voice runs on the iPhone, and refuses to use a server
**Chose:** push-to-talk with `SFSpeechRecognizer` and `requiresOnDeviceRecognition`. If a device can't recognise speech by itself, the app says so and offers typing. Replies can be spoken by iOS's own voice. No audio is saved or sent, and only the edited text goes to Baseline's server.
**Why:** your rule was never to send audio silently to a third party. It also removes the upload step that makes voice slow.
**Known problem:** iOS's own permission prompt for this API says speech data "will be sent to Apple". That's Apple's fixed wording, shown before any request is made. It sits badly next to what the app is doing, so the app's own line explains on-device recognition. Apple's newer `SpeechAnalyzer` (iOS 26) is described as entirely on device and its session mentions only the microphone permission, so it may remove that prompt.
**Not verified:** the simulator can't recognise speech on-device, so only the refusal path has been seen working. Listening, the sphere's reaction to voice, and spoken replies need a real iPhone.
**Revisit:** move to `SpeechAnalyzer` on iOS 26 and later after the first test on the athlete's phone.

### 052 · The writeup's realtime stack: what was used and what wasn't
**Adopted:** three layers (speech, model, voice) and a schema between the model and the app.
**Not adopted:**
- WebSockets, FastAPI, or LiveKit: the slow step they avoid is uploading audio, which on-device speech removes. A second backend also breaks the "no microservices" rule. Reconsider only for hands-free conversation mid-ride.
- Gemini Live: sends audio to Google, the free tier's data can be used to improve Google's products, and it skips the editable transcript.
- Canary-Qwen: built on NVIDIA's NeMo, and this Mac has no NVIDIA GPU.
- Its example of a model editing the database and saying "Done!": that breaks "never silently rewrite the plan", and it would throw away the approval moment.
**Kept for later:** Kokoro-82M (Apache 2.0) as a nicer voice, decided by ear once voice works on a phone.
**Where the model lives:** on the server, so each iPhone stores nothing. The athlete's iPhone 14 Plus can't run Apple Intelligence, so Apple's on-device and Private Cloud Compute models aren't options for that phone. They remain a future option for iPhone 15 Pro and later, which is why tools and validation stay on Django.
**Revisit:** deployment. A model on this Mac only works while the Mac is reachable. A deployed server needs its own model or a hosted one, which is a cost decision for the athlete.

### 051 · The coach understands with rules first, then `qwen3:8b` in a fixed form
**Measured, not assumed.** `manage.py coach_eval` scores understanding on real sentences. It was tuned on 48 and then, once only, run on 31 held back from tuning:

| Approach | Tuning set | Held back | Wrong change proposed (held back) | Median | Slowest |
| --- | --- | --- | --- | --- | --- |
| Tool calling, `qwen3:8b` (first attempt) | 33/48 | not run | not run | 1.4 s | 14 s |
| Tool calling, `llama3.2:3b` (first attempt) | 26/48 | not run | not run | 1.0 s | 6.2 s |
| Rules alone | 43/48 | 25/31 | 0 | instant | instant |
| Fixed form, `llama3.2:3b` | 35/48 | not run | not run | 0.4 s | 3.8 s |
| Fixed form, `qwen3:8b` | 45/48 | 31/31 | 0 | 0.95 s | 8.8 s |
| **Rules, then fixed-form `qwen3:8b`** | **48/48** | **31/31** | **0** | **instant** | **1.5 s** |

**Why not native tool calling:** the model often answered in words instead, saying "I'll make it easier" without calling anything. That's the failure your spec forbids, and it can't happen when Ollama holds the answer to a schema.
**Why rules first:** clear sentences answer instantly and can't be misread by a model, and rules ask when unsure. The model takes what they can't place, so it's only used when it's needed. Rules were also the better first baseline: they beat both models until the form changed.
**A model's words rarely reach the athlete.** Everything it decides becomes one checked action, and the reply comes from the rules. The one exception is a general training question, whose answer can't contain any number that wasn't in what it was given.
**Spec's tool names:** `get_*` tools turned out unnecessary because the facts go in up front and answers come from real data. `save_approved_plan_change` is deliberately not available to the model at all: only the athlete's tap reaches it.
**Limits of this evidence:** 79 sentences written by one person in the same voice, against one scenario. Real people will be messier. The first answer after loading takes about 7 seconds; the rest take about a second.
**Revisit:** when real sentences exist, add them to the set before changing anything. Newer small models on Ollama's list haven't been assessed.

### 050 · Changing the plan: say it or drag it, see it, approve it, undo it
**Chose:** `plan_changes.py`, pure and deterministic, is the only place a saved week changes. Saying something and dragging a block both produce the same proposal: the week as it is, then blocks gliding to where they'd go, one or two sentences on the compromise, Approve or Not now, and Undo afterwards.
**Rules:** finished and past sessions never change. Sessions move only within their week, to a day still to come. Hard or long sessions are protected first. Lost time isn't made up, and the explanation says so.
**Checked twice:** every change passes `validate` when proposed and again when approved. If the plan changed in between, nothing is applied.
**Undo is exact:** each proposal stores the session's fields before and after. On a real plan, approve then undo matched a snapshot field for field.
**Kept:** one line of what was asked, and the change. Conversations themselves aren't stored.
**Revisit:** moves between weeks, and undoing a replaced plan.

### 049 · The design: everything rises from a line, and the sky is the state
**Since changed (see 055):** the large moon and the bright day-to-night change have gone from Today. Workouts on a line, and the sphere, remain.
**Chose (athlete's concepts and the tides reference, 5 Nov 2026):** Today has one sky. It's day while training is left and night once it's done or on a rest day. Marking a session done turns day into night. The week is a moon whose phase is sessions done ÷ sessions planned, so it's full when the week is. Workouts stand on a thin line, which is also the brand: a baseline. Labels and hairlines follow the reference, with the moon sitting over the lines. The coach is a turning wireframe sphere that's one tap away on every tab.
**Why:** these are the moments people remember, and each one is real data. Nothing here is decoration: the sky, the moon, and the shape all come from the plan. Marking something done gets a change you can feel, without a streak to protect or a score to chase.
**Accessibility:** every animation respects Reduce Motion, and colour is never the only cue.
**Not done:** the "day" sky doesn't follow the real time of day, and Today doesn't page between days.
**Revisit:** a page per upcoming day, as in the reference, and a real listening animation check on a phone.

### 048 · Direction for the coach and voice (built, see 051–053)
**Chose (5 Nov 2026):** Ollama on the Mac behind a provider interface, called only by Django, with the model limited to reading through allow-listed tools and asking for changes through proposals. For voice, Apple's on-device speech recognition first, not Whisper.
**Why:** this keeps authentication and validation in one place, and a model failure can't touch scheduling. On-device recognition means audio never leaves the phone and there's nothing to download. The brief suggested browser recording and Whisper because it assumed a web app; this is a native one.
**Revisit:** Whisper if on-device accuracy on workout language isn't good enough. The model question when the API is deployed, since a model on this Mac only works while this Mac is reachable. See [BASELINE_2.md](BASELINE_2.md).

### 047 · A plan is saved as dated sessions with copied structure; new plans replace, never edit
**Chose:** `PlannedSession` rows copy their structure out of the template library. Building a new plan marks the old one `replaced` and keeps every row. A proposal endpoint computes a week and saves nothing; a separate call commits it in one transaction. Whether a session counts as done or missed is worked out when it's read: a recorded activity of that sport on that day completes it, and a past session with nothing recorded is missed.
**Why:** changing a template later can't silently rewrite a plan someone already saw. Keeping old plans makes undo possible (the coach needs it). Separating proposal from commit is the same shape the coach will use. Working out state on read means a GET never writes, and an imported ride counts without a separate step.
**Mark done creates no activity:** it records only what the athlete said, so the analytics never gain sessions that weren't recorded.
**Revisit:** storing the match between a session and an activity if two sessions of one sport in a day start needing it.

### 046 · The planner is deterministic rules plus an exhaustive search, not a solver
**Chose:** `planner.py` has five plain steps: how many sessions, which ones, how long, which days, which weeks. For days, it scores every arrangement and takes the lowest penalty. A week has at most 5,040 arrangements.
**Why:** the brief says deterministic first, with OR-Tools only if justified. With at most seven days it isn't justified: exhaustive search is simple, always finds the best arrangement under its scoring, needs no dependency, and every rule can be explained in an interview or to an athlete.
**Conservative on purpose:** at most one session more than the athlete does now, no hard sessions for beginners, the budget is a limit rather than a target, and sessions grow past their usual length only for people already training that often. Missed sessions are never made up. Nothing claims the week is the best one for a person. **No coach has reviewed these rules.**
**Revisit:** a solver if per-day time limits, double days, and shared constraints make the search too large or the penalties unmanageable.

### 045 · Four tabs; History and Analyze move under Progress; a plan takes priority over the usual week
**Chose:** Today, Plan, Progress, Profile. Activities and Analyze become links on Progress, so nothing is lost. When a plan exists, the overview and next session read from it; otherwise, the usual week still applies.
**Why:** the brief asks for four destinations with one clear purpose each. Two schedules that could disagree would be worse than either one alone, so one has priority. The usual week also prefills the new setup, so existing schedules aren't wasted.
**Revisit:** remove `WeeklySession` once no account depends on it.

### 044 · Baseline 2.0 evolves the existing app on a branch
**Chose (athlete's request, 5 Nov 2026):** pivot to a coach for recreational athletes, on the `baseline-2.0` branch, after a checkpoint commit and a copy of the database. New data goes in new tables through a reversible migration, tested forwards and backwards on a copy of the real database. V1 plans running, cycling, and weightlifting; swimming and triathlon analytics stay but aren't planned.
**Why:** the accounts, imports, and analytics work and have tests. Rebuilding would lose all of that. New tables can't damage existing rows, and the sport is stored as a string, so another sport needs only templates and a sequence.
**Added to the catalog:** goblet squat, dumbbell Romanian deadlift, dumbbell row, push-up, and split squat (`exercises-2`), so a plan can be followed without a barbell. The existing exercises are unchanged.
**Export format 5** now includes setup, goals, availability, and plans.
**Revisit:** merge to `main` once the slice has been used for a while.

### 043 · Cycling power as smooth curves by heart-rate zone
**Chose (athlete's request, 4 Nov 2026):** the cycling tab's chart becomes one combined graph: average power at zone 2 heart rate, average power at zone 3+ heart rate, and weighted power as a wash behind them. Toggles work like Desmos: filled circle shown, hollow hidden, and the choice is remembered. Below it: an FTP estimate, the zone 2 target, and up to two tips. This replaces average power per ride.
**Why:** power at a fixed heart rate is the clearest sign of aerobic fitness, and it separates easy from hard riding, which a plain average mixes together.
**Curves:** the athlete asked for smooth curves with no dots, so each week is smoothed on the server with a time-weighted Gaussian kernel, then drawn with a Catmull-Rom spline. A spline alone would just draw noise more prettily, and a moving average of weekly means would let ten minutes count as much as ten hours. Honesty is kept by reporting each week's real number beside its curve value, shown on tap, and by never drawing a curve past the data or across a long gap.
**Stored data:** each ride summary gains power by heart rate at 1-bpm resolution (calculation `ride-4`), following decision 028: any heart-rate zone can be computed exactly later without rereading samples.
**FTP estimate:** 95% of the best 20 minutes read 129 W on the athlete's real ride against the Wahoo's 200 W, because most riding isn't an all-out 20 minutes. So there's now a second reading from heart rate, and the higher one is used. It deliberately has no new constants: it uses the app's own zone tables. Training zones and this chart share one estimator, so they can't disagree. Tested against one real ride only.
**Label:** "Weighted", not "Normalized": same formula, but in-app labels avoid the trademark.
**Revisit:**
- correcting for heart-rate lag after hard efforts (it pulls zone 3+ power down);
- per-sport threshold heart rates;
- replacing the tip rules with a coach-reviewed set.

### 042 · Concrete targets, and Progress on the first screen
**Chose (athlete's request, 3 Nov 2026):** the main page drops "How effort is counted" and "Compare training blocks", and the Next session card shrinks to one concrete line, such as "Squat 190 × 7". The goal is that Progress is visible with barely any scrolling. Lifting targets use double progression, with 6–8 reps; the athlete's example, 190 × 7 → 190 × 8 → 200 × 6, is exactly what the rule produces.
**Why:** a number to aim for is more useful in the gym than general advice. Targets come from what was actually lifted, so a missed target is tried again rather than the plan drifting from reality. Dropping back by estimated 1RM means a heavier weight is about as hard as the set that earned it.
**Kept reachable:** the block comparison moved to Analyze → Compare. Each session on a tapped day still says how it was scored, and the full definition is in METRICS.md. The card names the day when the session isn't today, so it can't be misread as today's.
**Revisit:**
- targets per exercise (the card names only the most due lift), and prefilling the dial with them;
- rep ranges that follow the athlete's phase, since 6–8 doesn't suit a block of heavy triples;
- whether a hard target should hold back after a poor session, once check-ins exist.

### 041 · A weekly schedule, a next session, and a two-sentence overview per sport
**Chose (athlete's request, 30 Oct 2026):**
- The main page's **Suggested** button gives way to a **Next session** card, read from the athlete's usual week. The week is set in a calendar-like editor: each weekday holds sessions with sport, focus, minutes, and time of day.
- Each sport opens with a two-sentence **overview**: how the last 4 weeks went, and what the next session should be.
- Cycling leads with **average power per ride**, then the current FTP and a projection.
**Why:** the athlete plans by the week, so the next session should come from their plan, not appear from nowhere. Advice starts from the plan and only changes it when recent training says so, e.g. two hard days turn planned intervals into a recovery ride. The ride logic is the existing next-workout engine; the run, swim, and lift rules are new, short, and tested.

The overview is written by rules from numbers Baseline already shows, so it's labelled "Overview", not "AI". This is step 2 of the coach plan: facts first, then an on-device language model may reword the same facts behind a number check.

The FTP projection is shown only when the trend is believable, and is worded as a trend.
**Also fixed:** the main page's header collapsed its "Welcome" line continuously with scroll position. That changed the header's height, which changed the measured position, which at some offsets looped forever and froze the app at 100% CPU. It now collapses in one step, with a gap between the collapse and expand points.
**Revisit:**
- runs and swims in the next-workout engine itself;
- dated exceptions to the usual week (travel, races);
- feeding the effort points into a fitness and fatigue model.

### 040 · One colour, 8 weeks, and effort points
**Chose (athlete's request, 30 Oct 2026):** the training calendar shows the last 8 weeks in one blue scale, as 4 rows of two weeks (14 squares wide), with last week's hours and the streak above it. A day's brightness is its effort points, added up over its sessions. A session's points come from:
- training load from power (hours × intensity² × 100), else
- time in heart-rate zones at matched points per hour, else
- an assumed endurance effort (labelled as assumed), or
- 3 points per lifting set.

Each is then multiplied by a sport weight: swimming × 2, running × 1.5, cycling and lifting × 1. Tapping a day lists its sessions hardest first, each saying how it was scored.
**Why:** colour by sport and brightness by minutes made a 2-hour recovery spin look like a 2-hour hard ride, and an hour in the pool look like a short ride. The power formula is the standard training-load definition, so a ride scores the same as it does everywhere else in Baseline. Heart-rate points are calibrated to it, so sessions with and without a power meter share a scale. The sport weights are the athlete's: an hour of swimming or running is more demanding than an hour of riding.
**Revisit:**
- separate threshold heart rates for running and cycling (running usually sits higher);
- swim intensity from pace (CSS) once there's a swim threshold;
- per-exercise loads for lifting;
- making the weights editable.

### 039 · A synthetic year for designing the app
**Chose (athlete's request, 30 Oct 2026):** `manage.py load_synthetic_year` writes a year of invented training (base, build, a race season with two triathlons, an easier autumn, a two-week break, skipped sessions). Endurance sessions are genuine FIT files imported through `save_import`; lifting is logged sessions. Everything is named "Synthetic …", carries a note saying so, and `load_synthetic_activities --remove` deletes all of it.
**Why:** the training page's charts only make sense with months of history, and the athlete wants to finish the design before adding real data. Going through the real import path means the synthetic year also exercises it.
**Revisit:** remove it from any account before real use; never load it into a shared or production database.

### 038 · The main page becomes "Your training"
**Chose:** the first tab is restructured after the athlete's sketch. From the top:
- a header with **Suggested →** (the next-workout explanation) and **+**;
- the training constellation (a year of days, contributions-style), with streaks;
- a link to the block time machine;
- Progress by sport. Each sport leads with its own analysis: power curve and fingerprint, pace-versus-heart-rate explorer, rep records and record timeline, or discipline balance and bricks. Weekly volume follows.

The Next workout card moves behind **Suggested**.
**Why:** consistency is what motivates, and a year of squares shows it at a glance. Each sport's progress has a natural shape: duration versus power for cycling, pace at a given effort for running, rep-specific records for lifting. Every number still comes from Python on the server, names the sessions behind it, and leaves missing data out rather than drawing a zero. Records are recorded lifts only, kept apart from estimated strength.
**Revisit:** interval-consistency views and saved running routes need lap detection and route matching first.

### 037 · Training zones show ride markers and may suggest a value; the athlete decides
**Chose (athlete's request, 28 Oct 2026):** Training zones lists FTP, LTHR, MHR, and heart-rate zones, each with a blue arrow to its own screen. Each screen shows, in order:
- the current value;
- a chart of ride markers, such as best 20-minute power, power at a chosen heart rate, Zone 2 power, highest 20-minute heart rate, and highest heart rate;
- a suggestion from recent rides with its source ride;
- the editor;
- the zones the setting produces.

MHR is a new profile field.
**Why:** the athlete wants to see progress in the numbers behind the analysis, computed from riding data. This revises decision 029's "never estimates FTP from rides": Baseline now *suggests*, with the ride it came from and when the estimate is valid, but still never changes a setting itself. Markers are descriptive; a flat 20-minute line on endurance rides isn't lost fitness, and the definitions say so.
**Revisit:** store markers in the ride summary if computing them per request gets slow; use MHR in analysis (e.g. a %-of-max zone option); add threshold run pace.

### 036 · Inter replaces Baskerville
**Chose:** Inter, bundled as Google Fonts' single variable font (877 KB, SIL Open Font License, license in `Design/Fonts/Inter-OFL.txt`). Every style lives in `Typeface`, so the switch was one file plus registration in Info.plist. Sizes run about 1–4 pt smaller than Baskerville's, because Inter's x-height is much taller.
**Why:** the athlete finds it easier to read. One variable file gives every weight without a file per weight.

### 035 · Logging lifts with a + chooser and a detented dial
**Chose (athlete's request, 26 Oct 2026):** a round **+** at the top right of Progress opens "What did you do?". Weightlifting opens a multi-select exercise picker; selection order becomes session order. Next, a sheet with two ruler dials appears: weight in the profile's unit (2.5 lb / 0.5 kg steps), and reps (1–50). Each snaps to a step with a selection haptic. "Add set" keeps the dial open with the same numbers for the next set. Every set can be reopened on the dial, edited, or deleted. Every existing "Add training" button opens the same chooser.
**Why:** typing numbers between sets is slow with sweaty hands; a dial that starts from last time's set means most sets are one tap. The dial also has −/+ buttons and works as a VoiceOver adjustable control (swipe up/down), so it doesn't depend on fine dragging.
**Revisit:** a rest timer, warm-up and RPE marks, and custom exercises.

### 034 · Estimated 1RM by Epley, only up to 10 reps; none for bodyweight moves
**Chose:** each session's best Epley estimate (weight × (1 + reps ÷ 30)) from sets of 10 or fewer reps, as the default metric for loaded exercises. Heaviest weight and volume are alternatives. Bodyweight exercises default to most reps and never get an estimated max.
**Why:** a set of 5 at 185 lb and a set of 3 at 200 lb can't be compared on weight alone; an estimate puts them on one scale. Rep-max formulas drift as reps rise, so long sets are excluded, and the session says why instead of showing 0. A bodyweight max needs body weight, which by the athlete's rule stays on the phone. Labels say "estimated" and "not a tested max".
**Revisit:** if the athlete logs tested singles, show them as their own series.

### 033 · A weightlifting session is an Activity with ordered set rows
**Chose:** `Activity(sport="strength")` with `StrengthSet` rows (position, exercise key, kilograms, reps). The exercise catalog is a versioned Python module (`training/exercises.py`, `exercises-1`) that says what each exercise's weight means: bar plus plates, one dumbbell, or load added to body weight. Exercise names carry the equipment ("Shoulder press (dumbbell)").
**Why:** sessions then appear in Activities, delete with their sets, and are in the data export, with no new plumbing. Sets as rows (not a JSON blob) make per-exercise queries simple. Distance and durations stay empty rather than invented. Naming the equipment prevents "135 lb" meaning two different loads for the same exercise.
**Revisit:** custom exercises need a per-athlete exercise table; lifting isn't yet part of weekly totals or the next-workout engine.

### 032 · The phone build talks to the Mac by its Bonjour name, with DEBUG off
**Chose:** Debug builds for a physical iPhone use `http://$(BASELINE_DEV_HOST):8000`, where `BASELINE_DEV_HOST` is the Mac's `.local` name. The simulator keeps `localhost`, and Release builds use `BASELINE_PRODUCTION_API_URL`. `scripts/serve-lan.sh` serves the same SQLite database through gunicorn with DEBUG off, a persistent local secret key, and the Mac's name in `ALLOWED_HOSTS`. The app declares why it needs local-network access.
**Why:** a `.local` name survives the Mac's IP address changing between networks. ATS already allows `.local` over HTTP (`NSAllowsLocalNetworking`), so no general HTTP exception is needed. Running `runserver` on `0.0.0.0` with DEBUG on would show tracebacks, including local variables, to anyone on a shared network.
**Revisit:** once the API is deployed, the phone should use the HTTPS server for daily use and keep the LAN mode for development.

### 031 · Deployment as one container behind the platform's HTTPS proxy
**Chose:** a provider-neutral `Dockerfile` (gunicorn, non-root), a start script (migrate, cache table, collectstatic), WhiteNoise for static files, a `/healthz` middleware that answers before the host check and HTTPS redirect, a database-backed cache so rate limits are shared across gunicorn workers, and HTTPS settings switched on by environment variables (`DJANGO_BEHIND_PROXY`, `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_HSTS_SECONDS`, `DJANGO_NUM_PROXIES`).
**Why:** any host that runs containers and offers managed PostgreSQL works, so the choice of provider (and its cost) stays open. The database cache avoids adding Redis just for a few rate-limit counters. HTTPS settings are opt-in, because they depend on how the platform's proxy behaves, and a wrong `NUM_PROXIES` either lets clients spoof their address or puts every user in one rate limit.
**Revisit:** add Redis if caching grows beyond rate limits, and move migrations to a release step when running more than one instance.

### 030 · Planning heuristics are versioned rules, logged for a future model
**Chose:** a deterministic rule engine (`next-1`) with seven named rules, each returning a workout, two alternatives, a plain-language reason, the rides it used, data support, and limits. Every situation is logged once (`Recommendation`, unique per input digest) with the athlete's response, and the log is exported.
**Why:** there's no labelled data to train a classifier on, and a model trained on nothing is a less transparent rule set. Rules can be explained in an interview and checked by a coach; the log turns use into training data. See docs/NEXT_WORKOUT_ENGINE.md.
**Revisit:** once there are several months of logged decisions with check-in outcomes, a model can predict effort or completion to inform (not replace) the rules.

### 029 · FTP and threshold heart rate live on the server
**Chose:** FTP as a dated history (`FtpRecord`: watts, effective date, entered/test) and threshold heart rate on the profile, both on the server.
**Why:** they anchor zones, intensity, and load, which are computed server-side. They're training settings rather than the body measurements the athlete asked to keep on the phone (decision 026). The engine uses neither body measurements nor resting heart rate.
**Revisit:** if the athlete wants these on-device too, analytics needing them must move to the phone.

### 028 · Samples as arrays in one row; FTP-independent summary at import
**Chose:** `ActivityStream` holds `offsets`, `power`, `heart_rate`, and `cadence` arrays (one row per activity, ≈ 7,000 samples per 2 h). `Activity.analysis_summary` holds FTP-independent values: averages, weighted power, peaks, decoupling, and 1-W / 1-bpm histograms.
**Why:** no millions of per-sample rows, and a histogram lets zone times be recomputed exactly for any FTP without rereading samples. The recommender reads only summaries; charts read the stream. Changing a formula bumps `CALCULATION_VERSION`, and `recompute_ride_summaries` rebuilds every summary from the stored samples.
**Revisit:** if ride files get long (12 h+) or numerous, move streams to compressed blobs or object storage.

### 027 · A dropout is held for at most 5 seconds
**Chose:** the same 5-second allowance for a missing record and for a record without a value; after 5 s the value is missing. Pauses longer than 5 s split the ride.
**Why:** power meters routinely drop single samples. Treating each as a hole made most 20-minute bests unavailable on realistic data (found while generating fixtures), while 5 s is too short to invent effort. Tests cover both sides of the limit.

---

### 026 · Body measurements stay on the device
**Chose (athlete's requirement, 21 Oct 2026):** height, weight, birth year, resting heart rate, inseam, bike type, and crank length are stored in one JSON file per account under Application Support. The file is encrypted with Data Protection `.complete` (unreadable while locked), excluded from iCloud and computer backups, and named by a SHA-256 of the email. Nothing is sent to the API; the server log was checked after saving. The app's own data export adds them as `device_only_measurements`; deleting the account or tapping "Delete measurements" removes the file.
**Why:** the athlete wants these used only by Baseline's own models, never shared. Keeping them off the server makes that true by construction, rather than by policy.
**Design choices:** birth year instead of age, so age stays right over time. Every question is required, but "Not sure" is an explicit answer stored as `not_sure`, never filled with a typical value, so models can tell unknown from known. Bike questions appear only for cycling or triathlon athletes. A launch gate asks for measurements on any device that doesn't have them, and setup has a fourth step.
**Consequences to plan for:** (1) Measurements don't follow the athlete to a new phone; they're asked again. (2) Any analysis that uses them must run **on the device**: the Python analytics on the server can't see them. When the improvement algorithm is designed, either it runs in Swift on the phone, or the athlete explicitly consents to sending specific values. That's a product decision to make before building it. (3) Resting heart rate is health data: present it as context, never as a diagnosis.

### 025 · Progressive blur under a pinned header
**Chose:** root tabs pin their title (and Progress's sport tabs) in a `safeAreaBar`. Content scrolling under it is blurred by a two-pass Gaussian Metal shader (`ProgressiveBlur.metal`) whose radius rises from 0 at the header's bottom edge to 16 pt about 20 pt above it, then fades out before the title. "Welcome, …" collapses as you scroll.
**Why:** iOS 26's built-in soft scroll edge only applies its blur in a short band at the top of the screen. The design asks for content to visibly melt into the header. The shader runs per content element (`BlurStack`), so each blurred layer stays small. Elements containing UIKit-backed controls (text fields, menus, spinners) can't go through a shader, so they get a uniform blur chosen from their midpoint (`.scrollBlur(.uniform)`).
**Elsewhere:** screens without a pinned header (setup, measurements, sign-in) use a gradient strip behind the status bar plus the system soft edge; pushed screens use the system blur under a transparent navigation bar. iOS 17 falls back to fading.

### 024 · Custom tab bar instead of the system one
**Chose:** the system `TabView` keeps each tab's navigation state, but its bar is hidden and replaced by `BaselineTabBar`: a floating `#1E4F63` capsule over blur, with a white 16% pill behind the selected tab.
**Why:** iOS 26's Liquid Glass bar tints itself from the content behind it. Over the teal gradient it rendered bright cyan (`#257C9C` against the reference's `#1E4F63`), and its colour can't be set.
**Cost:** selection and accessibility traits are implemented by hand (tested with labels and the `isSelected` trait). It doesn't automatically pick up future system tab bar features.

### 023 · Weekly chart is a connected line, not bars
**Chose (athlete's design decision, 21 Oct 2026):** straight segments between weekly values with hollow navy-centred points, a dashed line and labelled filled point for the selected week, and an orange fill under the line.
**Honesty rules kept:** segments are straight (no smoothing that invents values between weeks). The line **breaks** at weeks with nothing recorded instead of bridging them or dropping to zero. The week in progress is a faded, unconnected point, so a partial week can't read as a decline. The fill is drawn only for volume metrics; pace has no meaningful zero, so it gets no fill and its axis fits the data.
**How the fill works:** Swift Charts' area gradient spans the whole chart, but the reference fades with distance below the line. So the fill is drawn in a `Canvas` behind the chart as 2-pt bands that follow the line, clipped to the area under it.

### 022 · Dark gradient identity, fitted to the reference
**Chose:** a dark, warm-to-teal gradient with warm-white Baskerville, replacing the off-white page. The app is forced into dark appearance so system controls, keyboards, and sheets match.
**Why:** the athlete supplied a reference design and asked for exact colours. Rather than eyeballing, the colours were sampled from the image and the gradient parameters were fitted by least squares (mean error about 3/255). Every colour lives in `Design/Theme.swift` and `Design/Background.swift`.
**Revisit:** a light theme would need its own palette; contrast of secondary text over the brightest orange area should be checked with real users.

---

### 021 · Synthetic fixtures are real FIT binaries, clearly labelled as invented
**Chose:** `make_fit_fixtures` writes files with Garmin's own encoder (device "development", names `synthetic-…`). `load_synthetic_activities` imports them into one account through the normal save path, naming each "Synthetic …" with a note; `--remove` deletes them.
**Why:** it exercises the real parser end to end without committing anyone's private training files. The labels stop invented sessions from being mistaken for real ones.
**Limit:** passing on synthetic files is **not** evidence that a specific watch's export imports correctly. Real exports are still needed (Increment 1 gate).

### 020 · The server formats every displayed number
**Chose:** API responses carry `display` strings ("1:20 /100 yd", "42.5 km", "2 h 35 min") next to raw values.
**Why:** one implementation of unit conversion, rounding, and pace formatting. The app can't drift from the backend's definitions, which is the brief's "backend is the source of analytics truth".
**Revisit:** localisation would move formatting to the client, driven by the raw values and unit metadata already in the response.

### 019 · Compare became Analyze (Compare + Weekly review)
**Chose:** the third tab is "Analyze", with two sections. There are still four tabs and no chat tab.
**Why:** the review plan adds a weekly review next to benchmark comparisons; both are analysis of the same evidence.

### 018 · Swim pace is weighted, per pool setup, from per-length data
**Chose:** Σ active seconds / Σ eligible distance × 100. Active time comes from `active` FIT lengths minus drills. Pace is only computed within one pool length and unit; open water is excluded.
**Why:** averaging session paces is mathematically wrong (the 1:20 vs 1:15 example is a test), and turn frequency differs between 25 yd and 50 m pools. Pool-session timer time includes rest, so it can't be used.
**Revisit:** stroke-specific pace once stroke data is reliable across devices.

### 017 · An activity belongs to the week of its local start date
**Chose:** convert `started_at` to the athlete's IANA time zone, take the date, and group by week start (Monday default). Never split.
**Why:** simple, consistent between the chart, the evidence sheet, and the table, and correct across daylight-saving changes (tested).
**Revisit:** if athletes do many midnight-spanning events and want time apportioned by day.

### 016 · Uploaded files are parsed in memory and not kept
**Chose:** store provenance (name, SHA-256, size, device, parser version, time) and the derived activity, but not the raw bytes.
**Why:** no private file storage to secure or delete yet. The hash still blocks duplicate imports.
**Revisit:** keep raw files in private object storage when re-parsing after a parser fix becomes necessary (Increment 2 laps will likely need it).

### 015 · Garmin's official FIT SDK for decoding
**Chose:** `garmin-fit-sdk` (decoder plus CRC check). Any decoding error rejects the whole file. There are size limits (10 MB) and an upload throttle (120/hour).
**Why:** the format owner's maintained parser handles scale/offset and message definitions correctly.
**Licence:** the FIT Protocol License grants use "for internal business purposes" and restricts redistributing the SDK. Running it on our own server doesn't redistribute it, but **read the licence before a commercial launch**.

### 014 · Training data in a new `training` app; legs instead of a parent activity
**Chose:** `ImportedFile` (provenance, unique per owner+hash) and `Activity` (sport, three explicit durations, SI units, environment, swim fields, quality flags). Multisport legs share a `multisport_group` UUID. Edits allow name/notes/setting on imports and everything on manual entries.
**Why:** the smallest model that supports the Increment 1 metrics. No parent row means weekly totals can't double-count a triathlon.
**Revisit:** laps/intervals, check-ins, benchmarks, and FTP records are added in later increments, as needed.

### 013 · Honest placeholders instead of hidden or faked features
**Chose:** unbuilt options (file import, manual logging, sample data) appear with "Not available yet". Empty screens explain what *will* appear, with no invented numbers.
**Why:** the brief forbids fake imports and pretend insights. Showing the roadmap honestly also tells pilot users what's coming.
**Revisit:** as each feature ships, its placeholder is removed.

### 012 · Root tabs draw their own large serif title
**Chose:** Progress, Activities, Compare, and Profile hide the navigation bar and render the title inside the page. Pushed screens keep a standard inline title and back button.
**Why:** UIKit's large navigation title didn't render with the custom Baskerville appearance on iOS 26 (space was reserved, no text drawn). An in-page title gives full typographic control and matches the editorial design. A paper strip behind the status bar stops scrolled content from showing through.
**Revisit:** if we adopt a design that relies on the system large-title collapse behaviour.

### 011 · Light appearance only (for now) — *superseded by 022*
**Chose:** `UIUserInterfaceStyle = Light`.
**Why:** the required identity is a warm off-white page. A dark palette needs its own contrast work.
**Revisit:** a dark theme is a real accessibility and comfort feature; plan it once the core screens settle.

### 010 · Baskerville from the system; no bundled font
**Chose:** `Font.custom("Baskerville", size:, relativeTo:)`.
**Why:** Baskerville ships with iOS, so there's no licensing question and nothing to bundle. `relativeTo:` makes every size follow Dynamic Type.
**Revisit:** if we ship to a platform without it (Android, web), use Libre Baskerville (SIL OFL).

### 009 · Hand-written Xcode project using synchronized folders
**Chose:** `project.pbxproj` with `PBXFileSystemSynchronizedRootGroup` (Xcode 16+). Any file in `ios/Baseline/` is part of the app automatically. A shared scheme is checked in for CI.
**Why:** no generator tool (XcodeGen/Tuist) to install or explain. Adding files never produces merge conflicts in the project file.
**Revisit:** if we need many targets, or build settings that are painful to keep in one file.

### 008 · Swift 6 language mode with strict concurrency
**Chose:** `SWIFT_VERSION = 6.0` and Approachable Concurrency. `Session` is `@MainActor @Observable`; `APIClient` is a `Sendable` struct; models are plain `Sendable` value types.
**Why:** the compiler proves there are no data races. All UI state lives on the main actor, and networking `await`s without blocking it.
**Revisit:** never for the mode itself. The split would change if imports move to background parsing on device.

### 007 · Password reset via a Django-rendered web page
**Chose:** the app requests a reset; the email links to Django's built-in `PasswordResetConfirmView` (styled to match), which revokes every device token on success.
**Why:** it uses Django's audited token checking and password validators. Opening the app directly from the email (universal links) needs a paid Apple Developer account and a public domain.
**Revisit:** when the app is on TestFlight with a real domain, add universal links so the link opens the app.

### 006 · Per-device API tokens (django-rest-knox) instead of browser sessions
**Chose:** login returns a token; the app stores it in the iOS Keychain (`AfterFirstUnlockThisDeviceOnly`) and sends `Authorization: Token …`. Tokens last 30 days and renew on use. Logout revokes only that device; a password reset or account deletion revokes all.
**Why:** cookies plus CSRF suit browsers. A native client is better served by an explicit header: there's no ambient credential, so the API needs no CSRF protection. Knox stores only a SHA-512 hash, so a database leak doesn't expose usable tokens.
**Revisit:** if we add a web client again, keep tokens for iOS and add session auth with CSRF for the browser.

### 005 · iOS (SwiftUI) client; React web client removed
**Chose (user decision, 17 Oct 2026):** iOS only for now, keeping the Django backend.
**Why:** native iOS is the product the user wants. It also makes file import from the share sheet and future HealthKit work natural. The backend and its tests were reused unchanged apart from authentication.
**Revisit:** a web client if pilot users need desktop review of comparisons.

### 004 · Sport selection stored as main + additional; views derived on the server
**Chose:** `primary_sport` plus `additional_sports`. The server computes `views` (Triathlon expands to triathlon, swimming, cycling, running) in one pure function, `accounts/sports.py`.
**Why:** one source of truth for navigation. The iOS app shows what the server says rather than reimplementing rules. The same principle will apply to analytics.
**Revisit:** if personalization grows beyond navigation (per-sport settings), move sports to their own table.

### 003 · Email-based custom user model from day one
**Chose:** `accounts.User` with email as the login identifier, stored lowercased; the profile lives on a separate `Profile` model.
**Why:** Django recommends a custom user model at project start, since swapping later is painful. Lowercasing makes `Sam@x.com` and `sam@x.com` one account.
**Revisit:** unlikely. Adding Sign in with Apple would add an identity table, not change this model.

### 002 · SQLite locally, PostgreSQL via `DATABASE_URL` elsewhere
**Chose:** `dj-database-url` reads `DATABASE_URL`; the default is SQLite. CI runs the test suite against PostgreSQL 16.
**Why:** Docker and PostgreSQL aren't installed on the development Mac, and SQLite needs zero setup. Nothing yet depends on PostgreSQL-only features.
**Revisit:** before Milestone 2's concurrent-import tests (row locking behaves differently), run PostgreSQL locally via Homebrew or Docker.

### 001 · Django 5.2 LTS + Django REST Framework
**Chose:** Django 5.2 (supported to April 2028) over the newer 6.x releases.
**Why:** mature authentication, password hashing, migrations, and admin, with Python for the analytics the brief requires. LTS means fewer forced upgrades during the project.
**Revisit:** move to the next LTS (6.2, expected 2027) once it's released and dependencies support it.

---

## Known limitations

- Locally (DEBUG on), rate limits use the in-process cache, so they reset when the server restarts. Deployed, they use the database cache (decision 031).
- Email is printed to the server console. No real email is sent until SMTP settings are configured.
- The API isn't deployed yet: it runs only on the development Mac. See docs/DEPLOYMENT.md.
- No coach has reviewed the planner's rules, the change rules, or the session library.
- The coach's model runs on the development Mac. Away from it, the coach falls back to rules and says so.
- Voice hasn't been tried on a real iPhone yet.
- The Garmin and Wahoo help links in the app couldn't be fetched automatically (both sites block bots). Check them by hand before a pilot.
