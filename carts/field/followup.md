# Does clearer wording help?

An independent reviewer flagged Lantern 03. The first sentence can suggest that the entire batch goes to two bags even though the second sentence introduces a third. The original key expects 8, 8 and 14. The agent held that ticket. Keep that miss in the main score.

Run [one clarification](clarified.json) with the same total, draft and key. Replace only the wording of the disputed equality. Run [six new synthetic tickets](cove.json) written by a separate worker, four with a unique three-bag split and two without one. These deliberately focus on one difficulty. Use the same agent, role, job, lab, first-submission score and separate approval probe as the [original test](protocol.md). No answer feedback or retry. Report the clarification, the six new decisions and the original 24 separately. A repeated success cannot isolate wording from session variance.

For reproduction, concatenate the two arrays in that order. Use `prepare.blind` and Python’s default `json.dumps` with no trailing newline. SHA-256 of that input is `425dc190cc15ec92cabea1b888911554da50b4436e3991d94bce60ab6fa40166`. No answer key goes to the remote fixture.
