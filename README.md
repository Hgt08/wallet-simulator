# Digital Wallet & Settlement Simulator
Customer, Merchant and Admin portals. React (Vite), FastAPI, PostgreSQL, REST, JWT. All money movement is simulated.

## Run
`docker compose up --build`, then open http://localhost:8000

Without Docker (needs PostgreSQL with a `wallet` database):

    cd backend && pip install -r requirements.txt && uvicorn main:app --reload
    cd frontend && npm install && npm run dev

## Configuration
`DATABASE_URL`, `SECRET_KEY` (32+ random characters). Tables and demo data are created at first startup.

## Demo logins
| Role | Identifier | PIN/password |
|---|---|---|
| Customer | +231770000001 | 1234 |
| Merchant | mer_demo_001 | 1234 |
| Admin | admin | admin123 |

## Implementation notes
- Money is stored as integer cents.
- bcrypt hashes; 2-hour JWTs, revoked on logout; roles enforced by the API.
- Pending payments reserve funds; the wallet is debited only on success.
- Row locks and unique constraints block double processing and double settlement.
- Each success posts one debit (wallet) and one credit (merchant payable).
- Payable means posted but not yet settled. One batch is created per merchant.
- Portals poll every 5 seconds.

## Deploy (Render or Railway)
Push to GitHub, create a PostgreSQL instance, deploy the repo as a Docker web service, set both variables.
