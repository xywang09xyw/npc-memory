# AI Review Log - Context-Aware NPC Memory

## 1. Initial reviews and cross-review outcomes

**ChatGPT's initial review:** proposed A0, evaluation validity. Author-written scenarios and reaction bounds might reward author preferences; wording or leniency might explain higher player ratings. It warned that a working demo would not establish why the method works. It recommended a single-score baseline, component ablations, frozen scoring and non-author review, plus questions checking whether players noticed the relevant history.

**Claude's initial review:** also challenged author-defined judgments, but emphasized early player recruitment, overfitting, local setup and the size of a solo sprint. It requested traceable freezing, independent review, clear denominators, a simple baseline, parameter checks, exploit/replay checks and a plan for negative results. Its ranking of failure probabilities was an opinion, not measured evidence.

**Claude responding to ChatGPT:** accepted A0 as a stronger organizing idea and adopted the dialogue-confound and mechanism-understanding concerns. It argued that demand validation and execution gates must remain early priorities. It also called for equal tuning budgets and retained its concerns about parameters, exploitation and replay.

**ChatGPT responding to Claude:** accepted the core evaluation concerns, but distinguished missing controls from risks already acknowledged in the plan. It defended the narrow simulation boundary and targeted help-then-offense scenarios, cautioned against population claims from three players, and rejected adding a fourth participant merely as a tie-breaker. It favored practical controls over a larger research program and treated negative findings as useful results.

## 2. Where the reviewers agreed

- Authored rules passing authored checks cannot, by themselves, establish realistic behavior or general player benefit.
- Freeze evaluation cases and scoring before final tuning; non-author review should challenge subjective reaction bounds.
- A fair single-score comparison is needed before claiming that structured memory adds value over simpler state. Keep dialogue and input facts controlled.
- Report participant-level judgments, understanding of events and raw error counts. A three-person pilot is exploratory.
- Execute the early setup/player checks, protect the day-4 demonstration and test the anti-exploit and replay promises already made.

## 3. Differences, proposed decisions and reasons

| Difference                                                                                                                                         | Decision used in the revised draft and reason                                                                                                                                                                                                                                                                                  |
| -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| ChatGPT foregrounded A0; Claude accepted it but prioritized A1 demand validation and execution risk.                                               | Keep A1 as the first demand gate and add A0 as the evidence gate. Both can be checked early. Retain five assumptions by moving the former A5 affordability concern entirely into the existing runtime evaluation.                                                                                                              |
| Claude prioritized adding a single-score baseline now; ChatGPT made that necessary when claiming a benefit from richer structure.                  | Include the inexpensive scalar comparison in this sprint, with equal recorded tuning budgets. Defer broad ablations. If the comparison is not completed, do not claim that richer structure is better.                                                                                                                         |
| Claude wanted stronger thresholds, independent labeling and a fourth participant; ChatGPT warned about false precision and the tie-break proposal. | Keep three exploratory participants, rotate condition positions, report counts and individual disagreement. Request non-author review before interpreting subjective bounds as external evidence; if unavailable, report author-defined checks only. No arbitrary percentage superiority threshold or fourth-person tie-break. |
| Claude highlighted real-game inputs and low-fidelity presentation as risks; ChatGPT treated them as boundaries of this prototype.                  | Keep the free Python dots-and-buttons demonstration. State that game-state facts are supplied and that findings apply to this interaction class and simulation. Do not add a game engine or perception system.                                                                                                                 |
| Both valued sensitivity/exploit/replay checks, but differed on how much validation belongs in two weeks.                                           | Make exploit and replay checks explicit because they verify existing promises. Keep a small parameter sensitivity check optional and defer a broad audit.                                                                                                                                                                      |

## 4. One concrete review-driven change made to the draft

**Changed section:** SPRINT1.md, Section 8. The previous wording said to freeze eight check sequences before final tuning and to seek non-author review where possible, but did not make the freeze traceable or define what happens after inspecting results.

**Replacement now present in the revised plan:**

> expand 8 development fixtures to 12. Before final tuning, commit 8 separate check sequences, reaction bounds and scoring rules; record that commit ID. Tune only on development sequences. A non-author reviews bounds without seeing outputs; preserve disagreements. If unavailable, label the results author-defined checks. After inspecting check results, any revision makes those cases development data and needs a new check set for another generalization claim.

**Reason:** both models warned that the evaluation could reproduce the author's preferences or become another development set. The new protocol makes the timing and limitations explicit without claiming that a commit or independent review already exists.

Related edits define the scoring denominator, control player-facing wording, add the scalar comparison and document useful negative outcomes. The old statements that the board was uncreated and that cross-reviews were pending have also been corrected. Existing feasibility evidence is unchanged; no player results, local-machine run or repository action has been invented.
