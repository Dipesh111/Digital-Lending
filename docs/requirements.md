# Requirements

Test the app against this page. If the app behaves differently, you have found a bug. Dates are India dates, and all money is in whole rupees.

## 1. Accounts

| ID | Rule |
|---|---|
| ACC-1 | To register, a person needs a full name (up to 120 characters), a valid email, a mobile number and a password. |
| ACC-2 | A password has at least 8 characters, with at least one letter and one number. |
| ACC-3 | A mobile number has 10 digits and starts with 6, 7, 8 or 9. |
| ACC-4 | One email can have only one account. Capital letters make no difference. |
| ACC-5 | A 6-digit code is emailed after registration. The account works only after the code is entered. |
| ACC-6 | A code works for less than 5 minutes. After 3 wrong tries it is blocked. A new code replaces the old one, and can be asked for after 30 seconds. |
| ACC-7 | After 5 wrong passwords in a row, the account is locked for 15 minutes. |
| ACC-8 | A sign-in lasts 2 hours. |
| ACC-9 | Customers see only their own pages. Officers and managers see submitted applications. Admins see reports, imports and the audit history. |

## 2. Applying

| ID | Rule |
|---|---|
| APP-1 | A loan is ₹50,000 to ₹10,00,000, for 6 to 60 months, at 12% a year. |
| APP-2 | The customer is 21 to 60 years old on the day of applying. |
| APP-3 | The monthly income is ₹25,000 or more. |
| APP-4 | All EMIs together are at most 40% of the income: the EMIs the customer enters, the EMIs of active loans with us, and the new EMI. The share is not rounded before it is compared. |
| APP-5 | A draft can be saved, changed and finished later. The rules in APP-2 to APP-4 must be met when it is submitted. |
| APP-6 | Three documents are needed: PAN card, last 3 salary slips and a 6-month bank statement. |
| APP-7 | A document is a real PDF, JPG or PNG file of at most 5 MB. The content decides, not the name. The same file cannot be used for two documents. |
| APP-8 | A customer has at most one open application. Open means draft, checking credit score, with an officer, with a manager, or approved. |
| APP-9 | An open application can be withdrawn. |

## 3. Decisions

| ID | Rule |
|---|---|
| DEC-1 | The credit score is fetched after submitting. If the bureau does not answer, the application waits and is tried again every 10 seconds. |
| DEC-2 | Below 600: rejected automatically. 600 to 699: "Low score, check by hand". 700 or more: passed. |
| DEC-3 | An officer decides loans up to ₹5,00,000. Larger loans go to a manager, and only a manager decides them. |
| DEC-4 | A reason is needed to reject any loan, and to approve one with a score from 600 to 699. |
| DEC-5 | The customer sees the reason for a rejection. Notes on approved loans are for staff only. |
| DEC-6 | An application is decided once. |
| DEC-7 | The customer's status page changes by itself, and a decision is also emailed. |
| DEC-8 | An offer can be accepted for 7 days. |

| Score | Amount up to ₹5,00,000 | Amount above ₹5,00,000 |
|---|---|---|
| Below 600 | Rejected by the system | Rejected by the system |
| 600 to 699 | Officer, reason always needed | Manager, reason always needed |
| 700 or more | Officer | Manager |

## 4. Repayments

| ID | Rule |
|---|---|
| REP-1 | EMI = P × r × (1 + r)ⁿ ÷ ((1 + r)ⁿ − 1), where r is 1% a month. It is rounded to a whole rupee. |
| REP-2 | Interest for a month = balance × 1%, rounded to a whole rupee. The rest of the EMI is principal. |
| REP-3 | The last EMI takes up the rounding, so the final balance is exactly ₹0. |
| REP-4 | EMIs are due every month on the day the loan started. In a shorter month they are due on its last day. |
| REP-5 | A payment covers the oldest unpaid EMI together with its late fee. |
| REP-6 | One attempt never charges twice, whatever the number of clicks or repeats. |
| REP-7 | A declined payment changes nothing, and the customer can try again. |
| REP-8 | An EMI is overdue the day after its due date. A late fee of ₹500 is added once, from the 4th day after the due date. |
| REP-9 | A reminder is emailed once, up to 3 days before the due date. |
| REP-10 | A loan can be closed early when nothing is overdue. The customer pays the principal left, interest for the days since the last paid due date, and 2% of the principal left. |
| REP-11 | The loan closes when the last EMI is paid. |

## 5. Admin

| ID | Rule |
|---|---|
| ADM-1 | The nightly run marks overdue EMIs, adds late fees, sends reminders and ends old offers. It runs at 00:30, or when an admin starts it. Running it twice on one day changes nothing more. |
| ADM-2 | The summary counts submitted applications, not drafts. Its totals match the database. |
| ADM-3 | A customer file is a CSV of 1 to 10,000 rows with the columns `full_name,email,phone,date_of_birth,monthly_income`. |
| ADM-4 | Every row is either loaded or refused with a reason, so loaded + refused = rows. An email that is repeated or already loaded is refused. |
| ADM-5 | Every submission, decision, payment, late fee and import is in the audit history with the person and the time. |

## 6. Help

| ID | Rule |
|---|---|
| HLP-1 | The assistant answers from the loan rules and the customer's own loan. |
| HLP-2 | It never shares another customer's details and never promises an approval. |
