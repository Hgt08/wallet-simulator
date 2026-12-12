# Wallet Simulator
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

## Deploy (Railway)
- Push the project to GitHub – Upload the complete repository, including the frontend, backend, and root-level Dockerfile.
- Create a Railway project – Connect your GitHub account and select the wallet-simulator repository.
- Add PostgreSQL – In your Railway project, create a PostgreSQL database instance.
- Deploy the application – Deploy the repository as a Docker-based web service using the root-level Dockerfile.
- Configure environment variables – Set the following variables in the application service:
- DATABASE_URL – Reference the PostgreSQL service's connection URL using Railway's variable reference: ${{Postgres.DATABASE_URL}}
- SECRET_KEY – Set a secure, randomly generated secret key.
- Configure public networking – Generate a public domain for the application and ensure the target port matches the port on which Uvicorn is listening.
- Verify deployment – Open the generated Railway URL to access the Wallet Simulator and append /docs to access the FastAPI Swagger documentation.