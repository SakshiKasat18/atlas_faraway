# Atlas Assurance — Test Credentials

## Demo Login (no password — one-click role sign-in from landing page)
- **Authority**: `authority@nhai.gov.in` (Chief Engineer, NHAI)
- **Contractor**: role button labelled "Contractor" (EPC Contractor demo)
- **Inspector**: role button labelled "Inspector" (Field Inspector demo)

## API Auth
- Endpoint: `POST /api/v1/auth/demo-login`
- Body: `{"role": "authority" | "contractor" | "inspector"}`
- Returns JWT `access_token` for `Authorization: Bearer <token>` on subsequent calls.

## Canonical Demo Project
- ID: `PRJ-CMRL-P2-C4`
- Name: Chennai Metro Rail Project – Phase II
- Client Authority: Chennai Metro Rail Limited (CMRL)
- Sanctioned: ₹18,500 Cr
- Planned: 2023-04-01 → 2027-12-31
