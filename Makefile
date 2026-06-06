VENV       = venv
PYTHON     = $(VENV)/bin/python
PIP        = $(VENV)/bin/pip
APP_DIR    = /opt/snra/ministry
SERVICE    = snra-ministry
LOG_FILE   = /opt/snra/logs/ministry.log
BACKUP_DIR = /opt/snra/backups

.PHONY: install db-init db-seed superadmin start stop restart status logs test backup clean help

help:
	@echo ""
	@echo "SNRA Ministry Central — Available commands"
	@echo "------------------------------------------"
	@echo "  make install     Install Python dependencies"
	@echo "  make db-init     Create database tables + seed defaults"
	@echo "  make db-seed     Seed zones and academic year only"
	@echo "  make superadmin  Create a super_admin user (interactive)"
	@echo "  make start       Start the service"
	@echo "  make stop        Stop the service"
	@echo "  make restart     Restart the service"
	@echo "  make status      Show service status"
	@echo "  make logs        Tail live logs"
	@echo "  make test        Run smoke tests"
	@echo "  make backup      Backup MySQL database"
	@echo "  make clean       Remove compiled Python files"
	@echo ""

install:
	@echo "[SNRA] Installing dependencies..."
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip --quiet
	$(PIP) install -r requirements.txt --quiet
	@echo "[SNRA] Dependencies installed."

db-init:
	@echo "[SNRA] Initialising database..."
	@test -f .env || (echo "ERROR: .env not found. Copy .env.example to .env first." && exit 1)
	$(PYTHON) -c "from dotenv import load_dotenv; load_dotenv(); from app import create_app; app = create_app('production'); print('[SNRA] Database ready.')"

db-seed:
	@echo "[SNRA] Seeding default data..."
	$(PYTHON) scripts/seed.py

superadmin:
	@test -f .env || (echo "ERROR: .env not found." && exit 1)
	$(PYTHON) scripts/create_superadmin.py

start:
	@echo "[SNRA] Starting ministry service..."
	systemctl start $(SERVICE)
	@sleep 1
	@systemctl is-active $(SERVICE) && echo "[SNRA] Service started." || echo "[SNRA] ERROR: Service failed to start. Run: make logs"

stop:
	systemctl stop $(SERVICE)
	@echo "[SNRA] Service stopped."

restart:
	systemctl restart $(SERVICE)
	@sleep 1
	@systemctl is-active $(SERVICE) && echo "[SNRA] Service restarted." || echo "[SNRA] ERROR: Check logs."

status:
	@systemctl status $(SERVICE) --no-pager -l | head -20
	@echo ""
	@echo "--- Last 20 log lines ---"
	@tail -20 $(LOG_FILE) 2>/dev/null || echo "(no log file yet)"

logs:
	tail -f $(LOG_FILE)

test:
	@echo "[SNRA] Running smoke tests..."
	@test -f .env || (echo "ERROR: .env not found." && exit 1)
	$(PYTHON) -m pytest tests/ -v --tb=short
	@echo "[SNRA] Tests complete."

backup:
	@echo "[SNRA] Creating database backup..."
	@mkdir -p $(BACKUP_DIR)
	@. .env && mysqldump -u snra_user -p$$DB_PASSWORD snra_ministry \
		> $(BACKUP_DIR)/snra_ministry_$$(date +%Y%m%d_%H%M%S).sql
	@echo "[SNRA] Backup saved to $(BACKUP_DIR)"
	@ls -lh $(BACKUP_DIR)/snra_ministry_*.sql | tail -3

clean:
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@echo "[SNRA] Cleaned."
