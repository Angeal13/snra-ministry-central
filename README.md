# SNRA — Ministry Central Server
## Sistema Nacional de Registros Académicos
### República de Guinea Ecuatorial · Ministerio de Educación y Ciencia

[![Version](https://img.shields.io/badge/version-1.0.0-blue)](VERSION)
[![Python](https://img.shields.io/badge/python-3.11+-green)](requirements.txt)
[![Platform](https://img.shields.io/badge/platform-Ubuntu%2022.04%20LTS-orange)](README.md)

---

## Overview

The **Ministry Central Server** is the national authority node for SNRA. It holds
the master student registry, issues national student IDs, receives nightly sync
from all provincial zone nodes, and generates official transcript PDFs.

Schools do **not** connect here directly — they connect to their provincial zone node.

---

## Hardware requirements

| | Minimum | Recommended |
|--|---------|-------------|
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| CPU | 4 cores x86_64 | 4+ cores x86_64 |
| RAM | 8 GB | 16 GB |
| Disk | 200 GB SSD | 1 TB SSD |
| Network | 100 Mbps | 1 Gbps |

> **ARM / Raspberry Pi:** Not supported for the ministry server (requires MySQL 8).
> Use `snra-zone-node` on ARM hardware instead.

---

## Quick start

```bash
# 1. Clone
git clone https://github.com/your-org/snra-ministry-central.git
cd snra-ministry-central

# 2. Install everything (detects x86_64, installs Python, MySQL, Nginx)
sudo bash scripts/setup.sh

# 3. Configure
cp .env.example .env
nano .env   # Set DB password, JWT secret, server IP

# 4. Initialise database and create first admin
make db-init
make superadmin

# 5. Smoke test
make test

# 6. Check it is running
make status
```

---

## Makefile reference

| Command | Description |
|---------|-------------|
| `make install` | Create virtualenv and install Python dependencies |
| `make db-init` | Create all database tables and seed defaults |
| `make db-seed` | Seed zones, academic year, grading periods |
| `make superadmin` | Interactive: create a super_admin account |
| `make start` | Start the systemd service |
| `make stop` | Stop the service |
| `make restart` | Restart the service |
| `make status` | Show service status + last 20 log lines |
| `make logs` | Tail live application logs |
| `make test` | Run smoke tests against the running server |
| `make backup` | Dump MySQL to `/opt/snra/backups/` with timestamp |
| `make clean` | Remove `.pyc` files and `__pycache__` |

---

## Environment variables

See `.env.example` — every variable is documented inline.
Critical ones before first run:

```env
SECRET_KEY=<32+ random chars>
JWT_SECRET_KEY=<32+ different random chars>
DATABASE_URL=mysql+pymysql://snra_user:PASSWORD@localhost/snra_ministry
VERIFY_BASE_URL=http://192.168.1.10/verify
```

---

## Role hierarchy

| Role | Who | Access |
|------|-----|--------|
| `super_admin` | Ministry of Education | Full national access |
| `zone_admin` | Provincial education director | Own province only |
| `grade_staff` | Government data entry staff | Grade entry for assigned school |
| `school_viewer` | School principal / secretary | Read-only, own school |

---

## API summary

Full API documentation is in `docs/API.md`.

```
POST /api/auth/login              — authenticate
GET  /api/students/lookup         — search by ID or name+DOB
POST /api/students                — register new student
POST /api/grades/bulk-upload      — upload Excel grade sheet
GET  /api/grades/template         — download blank Excel template
POST /api/transcripts             — request transcript
GET  /api/transcripts/verify/<code> — public QR verification
POST /api/sync/push               — zone node nightly sync
GET  /health                      — health check
```

---

## Security checklist

- [ ] Secrets set in `.env` (never use example values in production)
- [ ] HTTPS configured (`scripts/setup_https.sh`)
- [ ] Firewall allows port 80 from intranet subnet only
- [ ] Daily backup cron job active (`make backup`)
- [ ] Log rotation configured (`scripts/setup_logrotate.sh`)
- [ ] `[SECURITY PARTNER]` — MFA enabled for super_admin
- [ ] `[SECURITY PARTNER]` — JWT secret rotated every 90 days
- [ ] `[NETWORK ENGINEER]` — sync port (5443) restricted to zone node IPs

---

## License

MIT — República de Guinea Ecuatorial, Ministerio de Educación y Ciencia
