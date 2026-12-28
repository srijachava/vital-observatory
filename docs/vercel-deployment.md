# Vercel deployment

Deploy the existing React frontend from `web/`. `web/vercel.json` selects Vite,
`npm run build:cloud`, and `dist`. Cloud mode uses the existing Supabase Auth,
Realtime subscriptions, owner-restricted data, and acknowledgment RPC directly.
The server secret, Kafka, Spark, data, and model checkpoints remain local.

## Status

Permanent production URL: https://vital-observatory.vercel.app

Deployment succeeded on 2026-12-28 UTC after the user authorized CLI access.
The Vercel account was verified as using the Hobby plan before deployment.
The production cloud build completed successfully. The previous temporary
deployment expired and is superseded by this account-owned deployment.

The free Hobby plan is in use, without selecting a Pro trial or paid add-ons.
The original Sites deployment remains available as a fallback.

## Subsequent deployments

The private GitHub repository is connected to the existing Vercel project.
Pushes to `main` trigger production deployments at
https://vital-observatory.vercel.app. Vercel builds from root directory `web`,
installs with `npm ci`, runs `npm run build:cloud`, and serves `dist`.
The project remains on Hobby. Production and preview connection values are
configured in Vercel environment settings rather than committed to GitHub.
Only the Supabase URL and publishable browser key are used by the frontend;
the service/server secret remains local. Browser configuration is visible in
compiled JavaScript, so data access relies on reviewer authentication and RLS.

To update the site, commit and push changes, then check the Vercel deployment
status associated with that commit. The repository remains private.

From `web/`, use the official Vercel CLI, sign in, and link the claimed project:

```sh
npx vercel login
npx vercel link
npx vercel deploy --prod
```

If later importing from Git, set the Vercel Root Directory to `web`.
The build command must remain `npm run build:cloud` so the hosted app uses
Supabase rather than trying to reach the local FastAPI server.

The reviewer keeps the same Supabase email and password and signs in once on
the new origin. No ChatGPT login is used. No redirect configuration is needed
for the existing password sign-in flow. Saved acknowledgments remain in the
same database. New live readings require the local streaming services and
publisher to run, just as on the previous hosting provider.

Verify all ten cards, detailed charts, Realtime incident updates, explicit-ID
Concern addressed writes and refresh persistence after reviewer sign-in.

Cloud builds read `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` from host environment settings or an ignored `web/.env.cloud.local` file. Copy `web/.env.example` when setting up a fresh checkout. Server secrets must never use a `VITE_` prefix.
