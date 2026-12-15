# 2026-12-15 Azure teardown

## 2026-12-15 decision: the Azure environment is deleted

The project was closed on 2026-12-13 and the environment still cost about $8.6 a month idle (disk about $4.8, public IP about $3.65, storage about $0.1; see `2026-11-16-m2-task-16-vm-refresh.md`). The owner asked in chat on 2026-12-15 to delete everything that bills. This replaces the decision of 2026-12-02 to keep the environment.

## 2026-12-15 milestone: `rg-cfdagent` no longer exists

The VM, network card, public IP and OS disk were deleted first, under the standing approval of CLAUDE.md rule 4. The owner then approved in chat deleting the whole resource group, including the storage account with the run results (not in git, not recoverable) and the Foundry account. The group-delete command is blocked by `.claude/settings.json`, so the owner ran it in their own terminal. Verified afterwards with `az group exists` (false) and an empty list of soft-deleted Foundry accounts. The run records of M3 that the report cites survive only as quoted in the journal, release notes and report.
