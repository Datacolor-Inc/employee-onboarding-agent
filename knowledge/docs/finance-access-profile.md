---
doc_id: finance-access-profile
title: Finance access profile
owner: Ledger system owner
role: finance
state: all
version: "1.0"
effective: 2027-01-01
status: fictional sample
---

# Finance access profile

## 1 Who this profile covers

### § 1.1 Job codes

This profile applies to approved finance and accounting job codes, including FIN-RA2, Revenue Accountant II. The job code in the HR system sets the profile. If the code is missing or not on the approved list, role-based access stays on hold until People Operations confirms it.

## 2 Access by stage

### § 2.1 Day-one tools

Four tools must be ready on day one for this profile:

| Tool | Access |
|---|---|
| Email | Standard account |
| Learning portal | Standard account |
| Close checklist | View and update assigned items |
| Ledger reports | Read only |

Chat, calendar, HR self-service, the service desk and the intranet open with the standard account and are not counted separately. The day-one rules are BASE-01 for standard tools and FIN-02 for finance tools.

### § 2.2 Released after training

Two permissions are held until both controls courses are confirmed under rule TRN-04:

- Ledger journal preparation
- Reconciliations

Once both completion IDs are confirmed, the employee is eligible. IT Access then releases the permission, and it counts as active only when the ledger confirms it.

### § 2.3 Owner approval only

The bank portal, vendor records and contract archive are not part of the standard profile. Each request needs a business reason and a decision from the owner of that system. Finishing training does not grant this access.

## 3 Restrictions

### § 3.1 Why some duties are separated

Separating duties means one person cannot create a financial record and also approve it. This reduces the chance of an error or fraud going unnoticed, and it gives auditors clear evidence that a second person checked the work.

### § 3.2 Journal access

Report viewing and the close checklist are day-one tools. Journal preparation requires both Financial controls essentials and Segregation of duties. The same user may never prepare and approve a journal.

### § 3.3 Blocked combinations

These combinations are always blocked under rule SOD-07:

- Prepare a journal and approve a journal
- Create a vendor and pay a vendor

The rule checks the full profile, including permissions that are still on hold. A request for journal approval is therefore blocked even before training is complete. A manager cannot override the rule. The blocked request goes to the ledger system owner, who names a separate reviewer.
