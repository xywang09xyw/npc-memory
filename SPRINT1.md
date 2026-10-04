# Sprint 1 - Context-Aware NPC Memory

Repository:[xywang09xyw/npc-memory](https://github.com/xywang09xyw/npc-memory)

Board: https://github.com/users/xywang09xyw/projects/1/views/1

## 1. Mission - working hypothesis

For RPG players who need an ordinary NPC's reaction to remain understandable after helping that character, Context-Aware NPC Memory is a shared decision module that connects recent help, later offenses and game time to one coherent response; unlike a current-event-only reaction rule, it uses that NPC's own interaction history to modulate consequences.

## 2. Primary user and scope

The primary user is me, the project author: an RPG player who has just rescued an ordinary NPC and continues exploring nearby objects. The next decision is whether to return an item, stop taking, or continue interacting. Three other RPG players will be invited to challenge this initial view; none has yet been recruited or tested.

Build a local Python simulation with three NPC dots and buttons. One service serves all NPCs; each NPC has separate memory. Start with one player and one unresolved property incident per NPC. Use authored dialogue and named character profiles. Commercial-game integration, free-form conversation, combat and a complete open world are outside this sprint.

If structured memory does not improve on the single score, report no demonstrated benefit from extra structure. A runnable module, reproducible comparison and negative findings remain valid deliverables. Evidence concerns this simulation, not general RPG experience.

## 3. Top five user stories and acceptance criteria

| ID / player need | Acceptance criteria for the two-week slice |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1 - Recognize help | Select an NPC dot; Rescue then Take affects that NPC only. An ordinary NPC gives a mild first response after recent rescue, without reporting. All NPCs call one service. |
| 2 - Remember change | Help has three levels; time and later offenses reduce its influence. Repeated taking can escalate. Returning an item gives no new gratitude; duplicate events do not count twice. |
| 3 - Respect context | Permission prevents accusation; unknown events cannot drive reactions; uncertain ownership prompts clarification. The principled profile uses a named, visible exception. |
| 4 - Match words/actions | One reaction drives dialogue and reporting. A competing alarm cannot contradict it. Save/load and replay preserve reactions, with state and configuration recorded. |
| 5 - Compare outcomes | Replay identical inputs under current-event, single-score and structured-memory policies. Report raw error counts and latency; collect exploratory player feedback without inventing outcomes. |

The linked board has To do, Doing and Done columns. Use the five stories above as real issues, copy their acceptance criteria and assign them to my account. Verify issue assignments and staff access before submission.

<!-- pagebreak -->

## 4. Feasibility - evidence already available

A fresh Python 3.12.14 environment installed the pinned dependencies. The preparation script loaded and validated 8 hand-authored development sequences containing 20 events and 3 NPC IDs. A headless GUI check rendered three NPC dots and four buttons. Recorded results: fixture structure PASS; GUI rendering PASS, using the SDL dummy display. This run was in the AI-assisted Linux preparation environment.

This demonstrates fixture access and usable GUI packages in the preparation environment. It does not demonstrate NPC decision quality, interactive desktop operation, a GitHub commit, or execution on my laptop. I will repeat setup locally and record the repository commit before submission. No external game data, API key or special hardware is needed.

## 5. Tools and execution

| Tool | Reason / cost or limit |
| --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| Python 3.12 reference | Readable shared decision code; free. Keep the tested reference environment separate from other course environments. |
| pygame-ce 2.5.7 | Draw NPC dots and handle local events; no service fee or request limit. |
| pygame_gui 0.6.14 | Ready-made buttons and text panels; no service fee. python-i18n 0.3.9 is pinned as its dependency. |
| JSON; csv; unittest; time | Standard-library fixtures, logs, invariant checks and timing; no additional service. |
| Git / GitHub; VS Code | Version history, issues, board, branches/PRs and local editing. No paid feature is required by this plan. |
| Laptop CPU | Local execution; no SCC, cloud compute or GPU requirement. Record actual laptop OS/CPU/RAM during the local run. |
| Two AI models (review only) | ChatGPT and Claude completed initial and cross-reviews; see [AI_REVIEW.md](AI_REVIEW.md). No runtime API; exact versions were not supplied. |

Before submission, commit the feasibility script, fixtures, run instructions in README, pinned requirements.txt and a no-key .env.example to the repository. These are runnable project support, not separate reports. Use a branch per story and PR before merge; the solo workflow is in [TEAM.md](TEAM.md).

## 6. Demo and schedule

**At the end of two implementation weeks I will show a player selecting NPC dots, rescuing one, taking and returning items, advancing game time, and seeing coherent reactions from the shared memory service, then replaying the same events against the current-event baseline end to end.**

| Window | Deliverable |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| Planning week | Publish this package; run setup locally; finish board issues; invite course staff; confirm review decisions and complete the first player check. |
| Days 1-7 | US1 and US2: shared state, button path, basic reaction, decay and repeated-offense behavior. |
| Days 8-14 | US3-US5: context, coordinated outputs, replay, controlled comparison and recorded demo. |

Dates are relative to the implementation start. The handout says the planning deliverables are due in one week; confirm the calendar deadline in the course system.

<!-- pagebreak -->

## 7. Assumptions, cheapest test and pivot

| Assumption | Test / decision rule |
| --- | --- |
| A1 - Players value continuity (first demand gate) | Before expanding code, show three RPG players matched current-event, context-aware and always-lenient sequences. Ask for coherence, reasons and enjoyment separately. |
| A0 - Evaluation can separate memory from author preference | Freeze scenarios and scoring before final tuning; obtain non-author review and compare a single-score baseline. Without these controls, limit the claims. |
| A2 - One shared model is sufficient | Review 12 development sequences. If more than 3 require NPC-specific exceptions, narrow the situation or revise the shared state. |
| A3 - Input facts are supplied | Fixtures state ownership, permission, severity and NPC knowledge. Missing facts cause clarification/no accusation. Real-game integration is outside this sprint. |
| A4 - Solo implementation fits two weeks | By day 4, run select -> rescue -> take -> reaction. If blocked, simplify graphics or use text UI; retain replay and baseline comparison, defer UI polish and broad ablations. |

**Pivot:** change the target interaction if fewer than 2 of 3 players notice the original discontinuity or prefer context-aware over always-lenient responses on coherence across the scenario set. This is an internal exploratory gate, not a population estimate. No participant results are claimed.

## 8. Evaluation with baselines

**Policies:** compare current-event rules, one relationship score and structured help/offense memory; run always-lenient as a diagnostic control. Share input facts, safety guards, warning state, output coordinator and dialogue templates. Single-score and structured policies use the same development set and a recorded equal tuning budget. The current-event policy omits help history. Broad ablations and the 60-sequence study remain later work.

**Freeze protocol:** expand 8 development fixtures to 12. Before final tuning, commit 8 separate check sequences, reaction bounds and scoring rules; record that commit ID. Tune only on development sequences. A non-author reviews bounds without seeing outputs; preserve disagreements. If unavailable, label the results author-defined checks. After inspecting check results, any revision makes those cases development data and needs a new check set for another generalization claim.

| Measure | Definition / planned check |
| --- | --- |
| Behavior | Report over-harsh and over-lenient counts as k/N. N is unique valid Take/Return events with prewritten, undisputed bounds. Rank ignore < mild request < warning < report. Score clarification separately; exclude duplicate/no-op events and report excluded counts. |
| Players | Three-person exploratory pilot; hide policy labels, match wording/style, rotate ABC/BCA/CAB (current-event/context-aware/always-lenient). This balances positions, not all order effects. Check event understanding; ask why the NPC reacted, then rate coherence 1-7 and enjoyment separately. Report each person and disagreements. |
| Runtime | Median/p95 decision time and state/save size at 100 and 1,000 logical NPCs on one machine. Report logging/rendering separately. |

**Existing promises to test:** repeated take/return must not farm gratitude; duplicate events must not update twice. Save/load and replay must preserve canonical decisions and state; reject out-of-order inputs consistently. Require zero output conflicts and knowledge/permission violations. These are targets, not results.

**Interpretation:** predeclare which help-then-offense failures should improve; report paired wins/ties/losses and any regressions. If time remains, check key parameters at default and +/-20%.

<!-- pagebreak -->

## 9. Related work - eight papers

The gap is a small, inspectable help/offense decision mechanism and its controlled evaluation, not the invention of NPC memory. The eight paper links below identify the sources and each entry states the remaining project question. These AI-assisted notes do not certify that I have personally read every paper.

**R1. [Bates (1994), The Role of Emotion in Believable Agents](https://doi.org/10.1145/176789.176803)** - Connects emotion with believable characters; this project must still define and test concrete reaction boundaries.

**R2. [McCoy et al. (2011), Comme il Faut](https://doi.org/10.1609/aiide.v7i1.12454)** - Reuses social knowledge and interaction rules; our open question is whether a compact help/offense model is sufficient.

**R3. [Evans and Short (2014), Versu](https://doi.org/10.1109/TCIAIG.2013.2287297)** - Combines autonomous characters with social practices; we isolate a small shared rule set instead of a complete story world.

**R4. [Mascarenhas et al. (2021), FAtiMA Toolkit](https://arxiv.org/abs/2103.03020)** - Provides reusable emotion and decision tools; the unanswered question here is the smallest state needed for this interaction.

**R5. [Marsella and Gratch (2009), EMA](https://stacymarsella.org/publications/abstracts/MarsellaCSR09-abstract.html)** - Models changing appraisal of a situation; our numerical gratitude and resentment rules remain hypotheses, not psychological constants.

**R6. [Park et al. (2023), Generative Agents](https://arxiv.org/abs/2304.03442)** - Uses experience retrieval, reflection and planning; we test a narrower deterministic mechanism with no runtime language model.

**R7. [Samuel et al. (2014), Introducing Story Sampling](https://mtreanor.com/publications/Samuel-StorySamplingFDG2014.pdf)** - Inspects meaningful sequences from play traces; we will review rescue, taking and return sequences as well as summary scores.

**R8. [McCoy et al. (2013), Prom Week](https://doi.org/10.1609/aiide.v9i1.12662)** - Makes social relationships playable through CiF; our comparison concerns ordinary RPG NPCs after help and later offenses.

## 10. Three lines on harm

Players may lose trust or face unfair consequences if the model uses facts an NPC could not know or treats one designer's social expectations as universal.

A realistic misuse is exploiting permanent forgiveness through repeated taking/returning, or using the system to reproduce punitive stereotypes in character profiles.

Keep rules and exceptions inspectable, prevent gratitude farming, test both error directions, and store only anonymous, minimal feedback with consent.
