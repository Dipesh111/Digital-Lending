# Answer key: stop here unless you want the answers

Switch on one bug at a time in the test tools, look for it, write a bug report, and only then compare it with this page.

.

.

.

.

.

.

.

.

.

.

.

.

| Bug | Level | What goes wrong | Breaks | How to see it |
|---|---|---|---|---|
| BUG-01 | Easy | A 61-year-old is accepted | APP-2 | Check the rules with a date of birth 61 years ago |
| BUG-02 | Easy | No reason is needed | DEC-4 | Reject a loan without a reason |
| BUG-03 | Easy | Any file is accepted as a document | APP-7 | Upload the CSV file as a PAN card |
| BUG-04 | Easy | The summary counts drafts too | ADM-2 | Start a draft as Kavya, then compare the summary with the database |
| BUG-05 | Medium | Only the new EMI is counted in the 40% limit | APP-4 | Enter other EMIs of ₹59,000 with an income of ₹60,000 |
| BUG-06 | Medium | An officer can approve any amount | DEC-3 | Approve Arjun's ₹7,50,000 as the officer |
| BUG-07 | Medium | Every nightly run adds another late fee | REP-8, ADM-1 | Run it twice and look at Rohit's loan |
| BUG-08 | Medium | A code never expires | ACC-6 | Register, move the clock 1 day, enter the code |
| BUG-09 | Hard | The last EMI does not take up the rounding | REP-3 | Accept Dev's offer and read the last balance |
| BUG-10 | Hard | After a short month, EMIs stay on the earlier day | REP-4 | Move the clock to the 31st of a month, start a loan, and read the due dates after February |
| BUG-11 | Hard | Anyone signed in can read any application by its id | ACC-9 | Open Meera's application id as Kavya |
| BUG-12 | Hard | The same payment request pays the next EMI too | REP-6 | Send one payment twice with the same Idempotency-Key |
| BUG-13 | Hard | Repeated emails in a file disappear without being reported | ADM-4 | Load a file with a repeated email and add up loaded + refused |

Checks in SQL that should return no rows:

```sql
-- A schedule that does not end at zero (BUG-09)
select loan_id from instalments i where number = (select months from loans l where l.id = i.loan_id) and balance <> 0;

-- More than one late fee on one EMI (BUG-07)
select loan_id, number, late_fee from instalments where late_fee > 500;

-- Two successful payments with one key (BUG-12)
select loan_id, idempotency_key from payments where status = 'SUCCESS' group by 1, 2 having count(*) > 1;

-- An import that lost rows (BUG-13)
select filename, total, loaded, rejected from import_batches where status = 'DONE' and total <> loaded + rejected;
```
