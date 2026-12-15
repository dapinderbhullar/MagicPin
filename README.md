# Vera

Vera generates WhatsApp-style messages for the Magicpin merchant engagement challenge. It combines category, merchant, trigger and customer data, checks consent, and tracks conversations to prevent duplicate sends.

## Run locally

Use Python 3.14 in a virtual environment.

```sh
python -m pip install -r requirements.txt
python bot.py
```

The service uses port 8080 by default. Local state is stored in SQLite. The free Render Blueprint uses PostgreSQL through VERA_POSTGRES_URL. Set environment variables in your shell or hosting dashboard using .env.example as a reference.

## API

| Method | Route | Purpose |
|---|---|---|
| POST | /v1/context | Store a versioned context |
| POST | /v1/tick | Generate up to 20 eligible actions |
| POST | /v1/reply | Continue, pause or end a conversation |
| GET | /v1/healthz | Check uptime and context counts |
| GET | /v1/metadata | Read submission details |

The default composer needs no API key. To enable the optional Groq editor, set VERA_LLM_PROVIDER=groq and supply VERA_LLM_API_KEY through a secret store. The service falls back to local rules if editing fails.

## Tests

Stop the local server and extract the supplied challenge archive into official/ before running the following commands.

```sh
python -X utf8 official/dataset/generate_dataset.py --seed-dir official/dataset --out expanded
python -X utf8 dataset.py
python -X utf8 -m unittest -v
```

The official challenge inputs are excluded from this repository. Use synthetic data only. The challenge endpoints are unauthenticated. Free Render services can sleep after inactivity, and the free PostgreSQL database expires after 30 days.
