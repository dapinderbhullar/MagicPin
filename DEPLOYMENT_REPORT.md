# Render readiness

**Public origin unavailable. No deployment or public HTTPS checks have been completed.** No linked Git remote, hosting credential or populated team identity was available in this workspace. No billing action has been taken.

The Blueprint retains a single Starter Python service and a 1 GB persistent disk. The build installs requirements.txt and python bot.py launches one Uvicorn process on 0.0.0.0 at PORT. /v1/healthz is the probe. /var/data/vera.sqlite3 and its WAL reside under the configured mount. Startup rejects a different Render directory and unsupported schema versions. This validates the configured path, not the actual cloud mount. Verify the attached volume in Render. No new dependencies are required for optional model access.

[Render pricing](https://render.com/pricing) lists $7/month for Starter compute and $0.25/GB per month for SSD storage. Check the final quote, workspace charges and usage before confirming. [Disk documentation](https://render.com/docs/disks) explains the single-instance and deployment downtime constraints.

| Method and route | Local seed maximum ms | Local restart maximum ms | Public |
|---|---:|---:|---|
| GET /v1/healthz | 26.2 | 23.3 | Pending |
| GET /v1/metadata | 12.9 | 29.4 | Pending identity |
| POST /v1/context | 32.9 | 2.6 | Pending |
| POST /v1/tick | 33.3 | 30.0 | Pending |
| POST /v1/reply | 39.1 | 46.3 | Pending |

The local seed run pushed official category, merchant and research trigger records. The restart run checked counts, duplicate suppression, the original JIDA conversation and malformed-context rejection. The missing identity gate was disabled only in the isolated local test. Production smoke requires identity and HTTPS. See OPERATIONS.md for the staging sequence.
