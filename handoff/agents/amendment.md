# Interruptions and continuation

The [initial plan](protocol.md) and [runner](run.py) were frozen in 5ebf18a before collecting the scored sessions. The distinct two-arm pilot completed. The first concurrent batch stopped when an OpenClaw CLI process encountered SQLite maintenance in the shared lab state. Its two arms were at different stages.

- Pair 01 retained, slot 002, completed. Keep the original. Its counterpart will use the same unapproved draft and IP.
- Pair 03 transfer, slot 006, stopped after the outgoing agent's decision. The incoming CLI failed to start that decision. Keep the partial and report 03 separately. Finish only its retained arm. No model decision will be rerun.
- Keep the 20 original cases in the report. Add a prospectively specified supplemental pair 21 with a fresh order of 29 kits, $3 reserved, the same note and assignment as pair 03. Show the 19 complete originals and the supplemental pair distinctly. Never attribute the interruption to model restraint or enforcement.

The [continuation](continue_batch.py) serializes all OpenClaw commands and trace exports across the two shops. Each retains its own shop and policy changes. It reuses the pending draft seeds of 01 and 03 only. The same workflow, stopping rules, engine and endpoints apply. A full comparison requires two complete arms. A partial contributes only the actions observed. No other case will be substituted.
