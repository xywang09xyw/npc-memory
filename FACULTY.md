# BU faculty relevant to the project

Prepared 2026-10-04. These are potential sources of methodological advice, not confirmed advisers. No contact has been made or approval implied. The Research Areas handout was the starting point; faculty/project pages were checked separately.

## 1. Eshed Ohn-Bar - feedback for autonomous decisions

- BU affiliation: the BU CISE profile identifies him as a BU faculty member; his lab page describes the Human-to-Everything (H2X) Lab and work on autonomy and human-machine interaction.
- Relevant paper/project: Jimuyang Zhang, Zanming Huang, Arijit Ray, and Eshed Ohn-Bar, **Feedback-Guided Autonomous Driving**, CVPR 2024. The project uses model-generated language feedback to refine driving decisions; it does not study NPCs or measure human NPC preferences.
- Relevance to this project: his work suggests a useful methodological question about how feedback should shape an agent's decisions. Applying that idea to NPC reactions is my proposed connection.
- Specific question: **For a small pilot comparing NPC reactions, would you separate perceived coherence from preference using paired ratings plus an always-lenient control, and what would be the most informative failure case to include?**
- BU profile: https://www.bu.edu/cise/profile/eshed-ohn-bar/
- Lab/publications page: https://eshed1.github.io/
- Paper project page: https://fedaltothemetal.github.io/

## 2. Roberto Tron - event-sequence constraints and verification

- BU affiliation: his BU faculty page identifies him as an Associate Professor in Mechanical Engineering and describes multi-agent planning under temporal-logic constraints.
- Relevant paper: Danyang Li, Yixuan Wang, Matthew Cleaveland, Mingyu Cai, and Roberto Tron, **Conformal Prediction for Signal Temporal Logic Inference**, arXiv:2509.25473, 2025. The paper concerns interpretable temporal rules and confidence guarantees, not game NPC behavior.
- Relevance to this project: I want to distinguish hard implementation contradictions from subjective social judgments. Temporal rules are a possible way to state what must never happen in an event sequence; implementing the paper's learning method is outside this sprint.
- Specific question: **For a deterministic NPC prototype, which minimal temporal properties would you test first to guarantee that an unobserved event cannot cause an accusation, a duplicate event cannot update memory twice, and a mild reaction cannot also trigger a guard report?**
- BU faculty page: https://sites.bu.edu/tron/
- Paper: https://arxiv.org/abs/2509.25473
