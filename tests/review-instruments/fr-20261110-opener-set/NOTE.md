Fix-review 20261110T170729Z of d27d128 + 7a40903 (widened no-file-object opener set), read at 7a40903:
`mutate-opener-mechanisms.sh <repo> <rev>` reverts each named mechanism alone in a throwaway worktree
(measured 121/32/24/24 failed, full revert 184); `stdlib-opener-sweep.py <engine>` lists undecided
opener candidates over every stdlib module and its submodules (425 modules, 136 candidates);
`over-refusal-probe.py <engine>` plants legitimate and leaking shapes against the walk and census.
Committed once, no upkeep.
