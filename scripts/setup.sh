#!/bin/bash
# =============================================================================
# SNRA Ministry Central — Server Setup Script
# Supports: x86_64 (Ubuntu 22.04 LTS)
# NOT supported: ARM / Raspberry Pi (use snra-zone-node instead)
#
# Usage: sudo bash scripts/setup.sh
# =============================================================================
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(dirname "$SCRIPT_DIR")"

# ── Colour output ─────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; NC='\033[0m'
info()  { echo -e "${BLUE}[SNRA]${NC} $1"; }
ok()    { echo -e "${GREEN}[OK]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

echo ""
echo "============================================="
echo "  SNRA Ministry Central — Setup"
echo "  Sistema Nacional de Registros Académicos"
echo "============================================="
echo ""

# ── Architecture check ────────────────────────────────────────
ARCH=$(uname -m)
info "Detected architecture: $ARCH"

if [[ "$ARCH" == "aarch64" || "$ARCH" == "armv7l" ]]; then
    error "ARM architecture detected. The ministry server requires MySQL 8 on x86_64.\nUse snra-zone-node on this hardware instead."
fi

if [[ "$ARCH" != "x86_64" ]]; then
    warn "Untested architecture: $ARCH. Proceeding but errors may occur."
fi

# ── Root check ────────────────────────────────────────────────
[[ $EUID -ne 0 ]] && error "Run as root: sudo bash scripts/setup.sh"

# ── OS check ─────────────────────────────────────────────────
if ! grep -q "22.04" /etc/os-release 2>/dev/null; then
    warn "Ubuntu 22.04 LTS is recommended. Detected: $(grep PRETTY_NAME /etc/os-release | cut -d'"' -f2)"
    read -p "Continue anyway? [y/N] " yn
    [[ "$yn" != "y" ]] && exit 1
fi

# ── Step 1: System packages ───────────────────────────────────
info "[1/8] Installing system packages..."
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y \
    python3.11 python3.11-venv python3-pip \
    mysql-server libmysqlclient-dev \
    nginx ufw curl git build-essential \
    pkg-config libssl-dev
ok "System packages installed"

# ── Step 2: MySQL ─────────────────────────────────────────────
info "[2/8] Configuring MySQL..."
systemctl start mysql
systemctl enable mysql --quiet

# Prompt for DB password
read -s -p "  Enter MySQL password for snra_user: " DB_PASS
echo ""
[[ ${#DB_PASS} -lt 8 ]] && error "Password must be at least 8 characters"

mysql -u root <<MYSQL_SCRIPT
CREATE DATABASE IF NOT EXISTS snra_ministry CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'snra_user'@'localhost' IDENTIFIED BY '${DB_PASS}';
GRANT ALL PRIVILEGES ON snra_ministry.* TO 'snra_user'@'localhost';
FLUSH PRIVILEGES;
MYSQL_SCRIPT
ok "MySQL: database 'snra_ministry' and user 'snra_user' created"

# ── Step 3: App directory ─────────────────────────────────────
info "[3/8] Setting up application directory..."
INSTALL_DIR=/opt/snra/ministry
mkdir -p $INSTALL_DIR
mkdir -p /opt/snra/uploads/photos
mkdir -p /opt/snra/uploads/transcripts
mkdir -p /opt/snra/logs
mkdir -p /opt/snra/backups

rsync -a --exclude='.git' --exclude='venv' --exclude='*.pyc' \
      "$APP_DIR/" "$INSTALL_DIR/"
cd $INSTALL_DIR

python3.11 -m venv venv
venv/bin/pip install --upgrade pip --quiet
venv/bin/pip install -r requirements.txt --quiet
ok "Python environment ready"

# ── Step 4: .env ──────────────────────────────────────────────
info "[4/8] Configuring environment..."
if [ ! -f $INSTALL_DIR/.env ]; then
    cp $INSTALL_DIR/.env.example $INSTALL_DIR/.env
    SECRET=$(python3.11 -c "import secrets; print(secrets.token_hex(32))")
    JWT=$(python3.11 -c "import secrets; print(secrets.token_hex(32))")
    sed -i "s|SECRET_KEY=.*|SECRET_KEY=$SECRET|" $INSTALL_DIR/.env
    sed -i "s|JWT_SECRET_KEY=.*|JWT_SECRET_KEY=$JWT|" $INSTALL_DIR/.env
    sed -i "s|snra_pass_CHANGE_ME|$DB_PASS|g" $INSTALL_DIR/.env
    ok ".env created with generated secrets"
    warn "ACTION REQUIRED: Edit /opt/snra/ministry/.env"
    warn "  → Set VERIFY_BASE_URL to this server's IP"
else
    warn ".env already exists — skipping"
fi

# ── Step 5: Systemd ───────────────────────────────────────────
info "[5/8] Installing systemd service..."
cp $INSTALL_DIR/systemd/snra-ministry.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable snra-ministry --quiet
ok "Service 'snra-ministry' enabled"

# ── Step 6: Nginx ─────────────────────────────────────────────
info "[6/8] Configuring Nginx..."
cat > /etc/nginx/sites-available/snra-ministry <<NGINX
server {
    listen 80;
    server_name _;
    client_max_body_size 15M;

    location / {
        proxy_pass         http://127.0.0.1:5000;
        proxy_set_header   Host \$host;
        proxy_set_header   X-Real-IP \$remote_addr;
        proxy_set_header   X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_read_timeout 60;
    }

    # [SECURITY PARTNER]: add HTTPS block after cert issuance
    # listen 443 ssl;
    # ssl_certificate     /etc/ssl/snra/ministry.crt;
    # ssl_certificate_key /etc/ssl/snra/ministry.key;
    # add_header Strict-Transport-Security "max-age=31536000";
}
NGINX

ln -sf /etc/nginx/sites-available/snra-ministry /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl restart nginx
ok "Nginx configured"

# ── Step 7: Firewall ──────────────────────────────────────────
info "[7/8] Configuring firewall..."
# [NETWORK ENGINEER]: restrict to actual intranet subnet
ufw allow from 192.168.0.0/16 to any port 80   comment "Intranet HTTP"
ufw allow OpenSSH
ufw --force enable
ok "Firewall configured (192.168.0.0/16 → port 80)"

# ── Step 8: Permissions + start ───────────────────────────────
info "[8/8] Setting permissions and starting..."
chown -R www-data:www-data /opt/snra/uploads /opt/snra/logs /opt/snra/backups
chmod 750 /opt/snra/ministry/venv

systemctl start snra-ministry
sleep 2

if systemctl is-active --quiet snra-ministry; then
    ok "Service started successfully"
else
    warn "Service may not have started. Check: journalctl -u snra-ministry -n 50"
fi

# ── Setup logrotate ───────────────────────────────────────────
cat > /etc/logrotate.d/snra <<LOGROTATE
/opt/snra/logs/*.log {
    daily
    missingok
    rotate 14
    compress
    delaycompress
    notifempty
    sharedscripts
    postrotate
        systemctl reload snra-ministry 2>/dev/null || true
    endscript
}
LOGROTATE
ok "Log rotation configured (14 days)"

echo ""
echo "============================================="
echo "  Setup complete!"
echo ""
echo "  Health check: curl http://localhost/health"
echo "  Logs:         make logs"
echo "  Next steps:"
echo "    1. Edit /opt/snra/ministry/.env"
echo "       → Set VERIFY_BASE_URL to this server's IP"
echo "    2. cd /opt/snra/ministry && make superadmin"
echo "    3. make test"
echo "    4. Register zone nodes via the admin API"
echo "============================================="
