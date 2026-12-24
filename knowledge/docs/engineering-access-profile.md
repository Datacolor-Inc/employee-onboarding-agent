---
doc_id: engineering-access-profile
title: Engineering access profile
owner: Engineering platform owner
role: engineering
state: all
version: "1.0"
effective: 2027-01-01
status: fictional sample
---

# Engineering access profile

## 1 Who this profile covers

### § 1.1 Job codes

This profile applies to approved software engineering job codes, including ENG-SE2, Software Engineer II. The job code in the HR system sets the profile. If the code is missing or not on the approved list, role-based access stays on hold until People Operations confirms it.

## 2 Access by stage

### § 2.1 Day-one tools

Five tools must be ready on day one for this profile:

| Tool | Access |
|---|---|
| Email | Standard account |
| Learning portal | Standard account |
| Issue tracker | Create and update issues |
| Documentation site | Read and comment |
| Development environment | Own workspace only |

Chat, calendar, HR self-service, the service desk and the intranet open with the standard account and are not counted separately. The day-one rules are BASE-01 for standard tools and ENG-02 for engineering tools.

### § 2.2 Released after training

Access to your own team's code repositories is held until Secure coding and Change management are both confirmed under rule TRN-05. Each course needs its own completion ID. Access to another team's repository is an extra request.

### § 2.3 Owner approval only

Production systems are not part of the standard profile. Each request needs a business reason, a time limit and a decision from the engineering platform owner. Finishing training does not grant this access.

## 3 Restrictions

### § 3.1 Blocked combination

Writing a change and releasing it alone is always blocked under rule SOD-11. The rule checks the full profile, including permissions that are still on hold. A manager cannot override it. Blocked requests go to the engineering platform owner, who names a separate release approver.
