# ADR-0009: DynamoDB for records and the Feedback Ledger (replaces PostgreSQL)

- **Status:** Proposed (accepted when the pull request that adds it is merged)
- **Date:** 2026-12-21
- **Supersedes:** [ADR-0003](0003-single-postgres-database.md) (one PostgreSQL)
- **Builds on:** [ADR-0007](0007-orchestration-lambda-durable-functions.md) (Lambda durable functions), [ADR-0008](0008-control-plane-lambda-api-gateway.md) (control plane on Lambda)

## Context
PostgreSQL was chosen mainly because Temporal needed it, and to share one database across all flavors. ADR-0007 removed Temporal, and ADR-0008 moved the API to Lambda. PostgreSQL then became the only server that is always on, and the only reason the control plane needs a VPC, connection limits and RDS Proxy.

| | **DynamoDB** | PostgreSQL (RDS or Aurora) |
|---|---|---|
| Idle cost (on-demand) | Storage and backups only | Instance or minimum capacity |
| Works with Lambda | No connections, no VPC needed | Connection limits, VPC, RDS Proxy |
| Prevents double approval | Conditional writes, transactions | Transactions |
| Feeds Evals and Memory | Built-in change stream | Extra work |
| New, unplanned queries | Hard: lookups are planned first | Easy |
| Reports across projects | Export to S3, query with Athena | Direct SQL |
| Runs outside AWS | No | Yes |

## Decision
1. **DynamoDB is the only operational store** on AWS, in on-demand mode, with point-in-time recovery and KMS encryption.
2. **Three tables:**

   | Table | Holds |
   |---|---|
   | `sf-core` | Orgs, projects, Work Items, runs, gates, approvals, decisions, deployments, intake events, agent registry |
   | `sf-ledger` | Feedback Records, append-only |
   | `sf-locks` | Deploy locks, intake leases, work queue and slots |
3. **Moving only the ledger was rejected.** It would leave PostgreSQL running, and one approval would have to update two databases.
4. **Storage sits behind provider interfaces** (`RecordStore`, `LedgerStore`, `LockStore`), like every other pillar. `local` uses **DynamoDB Local** in Docker. A later non-AWS flavor could add a PostgreSQL implementation that passes the same conformance tests.
5. **Large content stays out:** artifacts, logs and long comments live in Git or S3, and records keep a reference. A DynamoDB item can hold at most 400 KB.

## Main lookups (the tables are designed around these)
Every key starts with the org id, so one org's data never mixes with another's. The one exception is the work queue (10 and 11). It holds only ids, numbers and times, and only the scheduler can read across orgs ([13 §2.6](../design/13-scaling.md)).

| # | Lookup | Served by |
|---|---|---|
| 1 | A Work Item with its runs, gates and approvals | `sf-core`, all under the Work Item's key |
| 2 | Work Items in a project, by state and newest first | `sf-core` index: project |
| 3 | Approvals waiting for a person or role, oldest first | `sf-core` index: inbox |
| 4 | The gate for a GitHub pull request, build or callback | `sf-core` index: external id |
| 5 | Agent versions, and which one is live | `sf-core`, agent name key |
| 6 | Feedback for a project in a time range | `sf-ledger`, project and month key |
| 7 | Feedback for an agent version | `sf-ledger` index: agent version |
| 8 | Feedback for a Work Item | `sf-ledger` index: Work Item |
| 9 | Who holds a lock, and until when | `sf-locks` |
| 10 | Waiting slot requests for a pool, by project and age | `sf-locks`, pool key |
| 11 | Slots in use, and which have expired | `sf-locks` index: running slots |

Reports and one-off questions use the S3 export with Athena, not table scans. **A new lookup in the product needs a review of this table.**

## Rules for correct data
- **Approvals:** one transaction checks that the gate is still open, records the approval, closes the gate and adds the ledger record. A second approval of the same gate fails.
- **Decisions read the table itself** with strongly consistent reads. Indexes can lag slightly, so they are only for lists.
- **Locks:** taken with a conditional write that also checks the expiry time. DynamoDB's automatic expiry only cleans up, because it can run late.

## Keeping the ledger append-only
Denying updates and deletes isn't enough, because a DynamoDB put can replace an existing item. So:
1. Only the gate-decision function may write to `sf-ledger`. Its role has no update or delete permission.
2. Every write requires that the record id doesn't exist yet.
3. A change stream copies each record to **S3 with Object Lock**. That copy is the tamper-proof one, and a daily job compares the two and raises an alarm on any difference.
4. Links from feedback to memories and eval cases are **separate new records**, never edits.

## Consequences
- ✅ No always-on server is left in the core AWS design, and no database to patch or resize.
- ✅ The control plane needs no VPC in the Starter setup.
- ✅ New feedback reaches Evals and Memory through the change stream.
- ⚠️ Lookups must be known early, and adding one later can mean a new index and a backfill.
- ⚠️ Reports lag behind live data, because they use exports.
- ⚠️ A non-AWS flavor would need a second storage implementation. If running outside AWS becomes urgent, revisit this decision.
- ⚠️ DynamoDB Local doesn't enforce IAM, so ledger permissions are tested in a real AWS account.
