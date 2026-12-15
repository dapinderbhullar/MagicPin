# Vera on Render Free

The public service uses Render Free web compute and a separate Free PostgreSQL database in Singapore. The deployment uses [dapinderbhullar/MagicPin](https://github.com/dapinderbhullar/MagicPin) on main with a Render Blueprint. The initial hosted build a21787e passed. No paid disk, provider key or payment method was added. The actual submission origin and post-restart measurements are recorded in the local release report to avoid advertising unauthenticated write endpoints in the repository.

The live service returned 200 for health and the seven metadata fields. The public seed exercise injected the original dentist, merchant and research event at the supplied simulated time. It checked the template, sender and conversation ID, confirmed a second tick was empty and obtained the expected wait decision. Initial maximum times in ms were health 11737.1 including first startup, metadata 420.2, context 496.1, tick 626.4 and reply 838.6.

Free Postgres expires January 14, 2027. External database access is disabled. The web service uses VERA_POSTGRES_URL from the Blueprint. Hosted startup fails closed if that variable is missing. For local development the default remains SQLite WAL. Render Free web instances can sleep after 15 minutes without inbound traffic. Visit /v1/healthz shortly before judging because a cold start may exceed the 30-second timeout. The workspace shares 750 monthly free instance hours across its web services. See [free tier limits](https://render.com/docs/free).

Use only synthetic challenge records. The contract does not authenticate writes or teardown. After judging, confirm teardown, remove retained data and retire the service.
