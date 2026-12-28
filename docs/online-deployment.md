# Online deployment

Current primary URL: https://vital-observatory.vercel.app. See
[Vercel deployment](vercel-deployment.md) for the free Hobby deployment.
The Sites deployment described below remains a fallback.

The React dashboard is built in cloud mode and hosted through Sites. It connects directly to Supabase Auth, Realtime, and owner-restricted tables. No private server key or patient data is bundled in the hosted source.

The reviewer uses the same Supabase email and password as the local dashboard. Sessions are separate for each web origin, so the first visit to the hosted URL requires sign-in.

## Access

The user explicitly authorized removing the ChatGPT sign-in requirement. The hosting audience now allows direct access to the application shell. Supabase reviewer login and owner-scoped row policies continue to protect patient data and acknowledgment actions.

Live URL is https://vital-observatory.floralapricot128.chatgpt.site/?reviewer=1. The query avoids a previously cached hosting sign-in redirect.

## Data flow

Kafka and Spark run locally. The FastAPI background publisher sends latest state, bounded chart windows, and grouped incidents to Supabase. The hosted React app receives updates from Supabase Realtime without loading the local API from another device.

The dashboard and saved history remain accessible when the Mac is offline. New vitals and model alerts require the local replay producer, Spark consumer, and API publisher to remain running. A stopped feed is marked stalled rather than simulated.

The online layout mirrors the Streamlit dashboard on port 8501: sidebar controls, two-column patient cards, selected-patient metrics, six default waveform charts, a multivariate overlay, and five analysis tabs. All nine channels are selectable. Dark mode and a phone sidebar are supported.

Charts provide the latest 300 seconds, the entire received case, and context around the latest Hybrid flag. Online chart windows use bounded uniform samples plus recent Hybrid flags (approximately 100–180 points per window). All counts, episodes, quality metrics and detector comparisons use the full-resolution input through the same Python analysis functions as Streamlit. Downloaded chart CSVs contain displayed samples, not the raw recording.

Kafka replay shows all ten cases. Incremental evaluation selects the three held-out cases from the existing prediction file, stored as a separate evaluation replay. Its raw model flags are research results rather than actionable streaming incidents.

## Acknowledgments

The hosted app submits explicit incident IDs through address_patient_incidents. The function runs with the reviewer's database identity and owner-scoped row policies. The reviewer can update acknowledgment columns only. Anonymous visitors cannot read patient data. Acknowledged incidents stay saved across devices.

Cards prioritize unaddressed incidents for the selected detector. The latest raw-flag detail panel is distinct from grouped actionable incidents. Historical incidents initialize silently; only newly arriving incidents trigger notifications, which expire within ten seconds. Plotly updates charts in place and preserves the user's zoom within the selected patient and chart view.

## Cost

No paid Supabase upgrade was selected. The project was created with a $0/month quote. This deployment uses the provided hosting service and existing Supabase free project. Provider limits still apply. Keep raw archives and local server credentials outside the hosted source.

## Rebuild and publish

The isolated source checkout is sites/vital-observatory-online. The React source also remains under web/ in the main project. Run npm run build:cloud --prefix web to build the original frontend in cloud mode.

Use the Sites workflow to save and deploy the isolated checkout. Do not push outputs/, .env files, patient recordings, model checkpoints, or server secrets to the hosting source repository.
