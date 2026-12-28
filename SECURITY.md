# Security and private data

Do not publish credentials or patient recordings in issues, pull requests, logs or commits. Report security concerns privately to the repository owner through an existing private channel. Include sanitized reproduction steps, never live keys or patient exports.

- Keep Supabase service/server keys and reviewer passwords off the browser and out of GitHub.
- `VITE_` variables are embedded in browser JavaScript. Only the Supabase URL and publishable key belong there. A publishable key is not a private server credential.
- Keep `data/`, `outputs/`, `.env` files, checkpoints and local setup configuration ignored. The one-time configuration file uses owner-only permissions.
- Preserve Auth, owner-scoped RLS, column-specific grants and invoker RPC checks. Review access policies before introducing another reviewer or data owner.
- Load only trusted joblib/pickle checkpoints. Bind unauthenticated local services to loopback.
- If a secret is exposed, revoke/rotate it through the provider before addressing repository history. Deleting a file alone does not remove earlier commits.

This research prototype is not certified for clinical use or regulatory compliance. Dependency checks and CI do not establish medical safety.
