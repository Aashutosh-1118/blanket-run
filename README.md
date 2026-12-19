# Blanket Run

Winter Hacks 2026 (WeMakeDevs x AWS Builder Center). Helps a volunteer group turn donated
blankets and jackets into deliveries: see stock at each collection point, see what shelters
asked for, claim a bundle, deliver it.

**The hard part we solved:** two volunteers can never claim the same bundle, and a shelter
changing its request mid-route can never leave stock wrong. Each claim is one DynamoDB
transaction (bundle must be available AND the shelter's request version must be unchanged).

## Run locally (no AWS account needed)
1. `cd backend && pip install boto3 "moto[dynamodb]" pytest`
2. `python -m pytest -q` (7 tests)
3. `python dev_server.py` (leave it running, API on port 3000)
4. In a second terminal: `cd frontend && npm install && npm run dev`
5. Open the URL Vite prints, click "Load sample data".

## Deploy on AWS
Backend (Lambda + API Gateway + DynamoDB):
1. `sam build && sam deploy --guided --region ap-south-1`
2. Copy the `ApiUrl` output.

Frontend (Amplify Hosting):
1. Push this repo to GitHub.
2. Amplify console > New app > Host web app > pick the repo. It reads `amplify.yml`.
3. Add environment variable `VITE_API_URL` = the ApiUrl value, then redeploy.

## AWS services
Lambda, API Gateway (HTTP API), DynamoDB (transactions), Amplify Hosting.
