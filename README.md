# Digital Lending

A loan application and repayment app, built for practising software testing. Customers check their EMI, apply with documents and repay. Loan officers and managers decide. Admins run reports, imports and the nightly job.

**Stack:** Python 3.13, FastAPI, SQLAlchemy, PostgreSQL 16, Celery with Redis, React, TypeScript, Nginx, Docker.

## Start it

You need Docker Desktop.

1. **Create your private values, once.** On Windows, double-click `setup.cmd`. On Mac or Linux, run `./setup.sh`.
2. **Start the app:**

   ```
   docker compose up --build
   ```

3. Open http://localhost:4000.

| What | Address |
|---|---|
| App | http://localhost:4000 |
| API documentation (Swagger) | http://localhost:4000/docs |
| Emails the app has sent | http://localhost:8026 |
| Database | `localhost:5433`, database `lending`, user `lending` |

The addresses differ from the Ticket Booking app, so both can run at the same time. To stop, press Ctrl+C. To delete all data as well, run `docker compose down -v`.

## Where the passwords are

**There are none in this repository.** The setup script writes random values to a file called `.env`, which Git ignores. Open `.env` in Notepad to see yours:

| Name | What it is for |
|---|---|
| `SEED_PASSWORD` | The password of all the sample accounts |
| `TEST_KEY` | Opens the test tools |
| `DB_PASSWORD` | The database |
| `JWT_SECRET` | Signs the sign-in tokens |

The app does not start if a value is missing. If you delete `.env` and run setup again, also run `docker compose down -v`, because the old database still has the old password.

## Sample accounts

| Email | Who |
|---|---|
| kavya@example.com | Customer without an application |
| meera@example.com | Customer with a loan, 2 of 24 EMIs paid |
| rohit@example.com | Customer whose EMI was due 10 days ago |
| farah@example.com | Customer waiting for an officer, low credit score |
| arjun@example.com | Customer waiting for an officer, ₹7,50,000 |
| dev@example.com | Customer with an approved offer |
| officer@example.com | Loan officer |
| manager@example.com | Manager |
| admin@example.com | Admin |

## For testers

- **Requirements:** [docs/requirements.md](docs/requirements.md)
- **Test cases:** [docs/test-cases.csv](docs/test-cases.csv), which also opens in Excel.
- **Postman:** see below.
- **Test tools:** http://localhost:4000/test-tools, with your `TEST_KEY`. Reset the data, move the clock, make the credit bureau slow or unavailable, and switch on 13 practice bugs. All bugs are off at the start.
- **Answers:** [docs/answer-key.md](docs/answer-key.md). **Don't open it, or `controls.py`, until you have tried.**

### Postman

1. In Postman, choose **Import** and pick two files from the `postman` folder: `Digital-Lending.postman_collection.json` and `local.postman_environment.json`. The setup script made the second one with your private values, and Git ignores it.
2. Choose the environment **Digital Lending (local)** at the top right.
3. Run the folders in order. The first one resets the data.

Requests that upload a file need the files in `postman/files`. If Postman shows a warning, choose the file again in the **Body** tab.

## Work on the code

`backend/app` has one file for each part: `accounts`, `applications`, `loans`, `imports`, `admin`, `help`, `testtools`, `tasks` (background work) and `rules` (the arithmetic, without a database).

The unit tests in `backend/tests` need PostgreSQL, Redis and a database whose name ends in `_test`. They take `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `TEST_KEY` and `SEED_PASSWORD` from the environment. `.github/workflows/ci.yml` shows a complete example.

For the screens: `cd frontend`, `npm install`, `npm run dev`.

## Put it online

In `.env`, set `TEST_MODE=false` **before the first start**, and empty `TEST_KEY` and `SEED_PASSWORD`. This turns off the sample accounts, the test tools, the bugs and Swagger. Then create the first admin; the command asks for a password and does not store it anywhere:

```
docker compose exec api python -m app.create_admin you@yourcompany.com
```

Put HTTPS in front, set `MAIL_HOST` and `MAIL_PORT` to a real mail server, and back up the database and the `files` volume.

## Known limits

- **This is a practice app.** The credit bureau and all payments are fake. Never upload real documents or lend real money with it.
- The help assistant answers from fixed rules. It is not an AI model.
- There is no password reset, and no limit on requests per address.
- Signing out forgets the token in the browser, but the token itself stays valid until it expires after 2 hours.
- An EMI is always paid in full; part payments are not possible.
