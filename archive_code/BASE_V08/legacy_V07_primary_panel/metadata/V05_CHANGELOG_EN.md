# Historical solver-status validation

The primary evidence panel is unchanged: 85 instances, 510 archived completed
runs, and 255 method pairs. The V04 statistical code, source analysis inputs,
expected numeric tables, Figure 1, independent reference files, and original
terminal JSON bytes are preserved. V05 does not admit new timing observations.

## Corrected implementation

`src/frozen/` remains the historical implementation. `src/validated/common/`
is the separately versioned V05 implementation. It preserves the objective
bounds, weights, priorities, and PEA child-generation rules.

The V05 backend requires successful HiGHS execution. Only a proven infeasible
model may return a missing solution. Other nonoptimal statuses raise
`SolverUnresolvedError`. The oracle independently checks the returned status
and rejects infeasibility after an already optimal stage as inconsistent.
Existing worker ERROR handling then prevents exact acceptance and prevents
the unresolved task from incrementing the infeasible counter.

The historical code could conflate nonoptimal statuses with infeasibility.
The original aggregate terminals do not preserve every individual MILP status;
V05 does not retrospectively prove that this path was never taken. Full archived
front/reference equality supports the accepted output sets. New software tests
do not remeasure or replace all 510 historical runs.

## Checks actually performed

- Ten unit-test methods cover 99 backend/oracle/traversal scenarios, using
  mocked statuses without optimization.
- Eight small end-to-end validation runs: both methods on AP p3 n5 instance 1,
  KP p5 n10 instance 1, and TSP p4 n6 instance 1 at one worker, plus both methods
  on the same small TSP at two workers. These execute 2,593 MILP solves.
- All eight match the archived full reference sets and feasible, infeasible,
  scalarization, and MILP counters. Their elapsed times are validation records,
  excluded from every primary performance table and bootstrap calculation.
- Two injected worker checks return a time-limit status at the oracle boundary,
  execute zero optimization calls, produce FAILED_WORKER, increment no infeasible
  counter, and cannot receive exact acceptance.
- The archived 510-terminal/reference evidence and original analysis are checked
  independently of these software regressions.

The validation is limited to the stated cases. It is neither a renewed performance
study nor a proof of numerical exactness for arbitrary coefficients or instances.

The Turkish model appendix also uses 16 native editable inline Word math symbols in place of plain-text variable notation. This is a notation change, with all displayed equations retained.
