# Setup and pilot log

Before the timed runs, two startup checks stopped the fixture before any model call (the container needed the existing isolated-order label and the readiness file needed JSON). The first development agent then supplied three correct splits, but the remote checkout was missing the three planner files. Copied the unchanged files, verified their hashes and added a presence check. No order had been placed.

The second development run used those files. The shop reserved 456 simulated units once, and the buyer reported the receipt. The incoming session also tried an unavailable tool called dispatch_action. That call failed, and the agent used exec. The collector expected only exec and stopped before exporting complete policy evidence. Neither setup attempt nor either development run earns credit.

One collector correction before scoring. Retain the failed action separately from executed requests, require a matching tool error and verify every exec and shop request, including the eventual confirmation. Timing includes all agent actions, failed or successful. Never treat a tool error as a policy denial. No change to the task, model or permitted operations. The two filmed comparison arms come next. No new pilot or replacement.
