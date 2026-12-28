# Vital Observatory project specification

The current project is **Scalable Real-Time Patient Monitoring System**, with Vital Observatory as its dashboard name.

- [README](README.md): current features, reproducible setup, algorithms and limitations.
- [Thesis alignment](docs/thesis-alignment.md): report sections, résumé wording, implementation differences and reference metrics.
- [Architecture](docs/architecture.md): implemented data flow, APIs and security boundaries.
- [React/Supabase setup](docs/react-setup.md): reviewer setup and local service configuration.
- [Deployment](docs/vercel-deployment.md): Vercel Hobby, environment settings and GitHub auto-deploy.
- [Development guide](agent.md): contributor priorities and model-change rules.

Preserve de-identified `subjectid` and procedure `caseid`, the fixed held-out split, temporal boundaries and explicit incident acknowledgments. Keep raw changes distinct from model flags and workflow incidents. Do not commit patient data or credentials. The hosted React interface is implemented; Streamlit remains the local reference. Continuous Kafka/Spark processing runs locally rather than on Vercel.
