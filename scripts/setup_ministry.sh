#!/bin/bash
# =============================================================================
# SNRA Ministry Central — Server Setup Script
# Run once on the Ministry of Education server (Ubuntu 22.04 LTS recommended)
# Run as: sudo bash setup_ministry.sh
# =============================================================================
set -e

echo "============================================="
echo "  SNRA Ministry Central — Setup"
echo "  Sistema Nacional de Registros Académicos"
echo "============================================="

# ── System packages ───────────────────────────────────────────────────────────
echo "[1/7] Installing system packages..."
apt-get update -qq
apt-get install -y python3 python3-pip python3-venv mysql-server \
    libmysqlclient-dev nginx ufw curl git

# ── MySQL setup ───────────────────────────────────────────────────────────────
echo "[2/7] Configuring MySQL..."
systemctl start mysql
systemctl enable mysql

# Create DB and user
# [SECURITY PARTNER]: change these passwords in .env before running
mysql -u root <<EOF
CREATE DATABASE IF NOT EXISTS snra_ministry CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'snra_user'@'localhost' IDENTIFIED BY 'snra_pass_CHANGE_ME';
GRANT ALL PRIVILEGES ON snra_ministry.* TO 'snra_user'@'localhost';
FLUSH PRIVILEGES;
EOF
echo "  MySQL: database 'snra_ministry' ready"

# ── App directory ─────────────────────────────────────────────────────────────
echo "[3/7] Setting up application directory..."
mkdir -p /opt/snra/ministry
mkdir -p /opt/snra/uploads/photos
mkdir -p /opt/snra/uploads/transcripts
mkdir -p /opt/snra/logs

cp -r . /opt/snra/ministry/
cd /opt/snra/ministry

# Python virtual environment
python3 -m venv venv
source venv/bin/activate
pip install --quiet -r requirements.txt
echo "  Python environment ready"

# ── Environment config ────────────────────────────────────────────────────────
echo "[4/7] Configuring environment..."
if [ ! -f .env ]; then
    cp .env.example .env
    # Generate random secrets
    SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    sed -i "s/REPLACE_WITH_STRONG_RANDOM_STRING/$SECRET/" .env
    sed -i "s/REPLACE_WITH_DIFFERENT_STRONG_RANDOM_STRING/$JWT_SECRET/" .env
    echo "  .env created — IMPORTANT: update DATABASE_URL and VERIFY_BASE_URL"
else
    echo "  .env already exists, skipping"
fi

# ── Systemd service ───────────────────────────────────────────────────────────
echo "[5/7] Creating systemd service..."
cat > /etc/systemd/system/snra-ministry.service <<EOF
[Unit]
Description=SNRA Ministry Central API
After=network.target mysql.service

[Service]
Type=simple
User=www-data
WorkingDirectory=/opt/snra/ministry
EnvironmentFile=/opt/snra/ministry/.env
ExecStart=/opt/snra/ministry/venv/bin/python run.py
Restart=always
RestartSec=5
StandardOutput=append:/opt/snra/logs/ministry.log
StandardError=append:/opt/snra/logs/ministry.log

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable snra-ministry
systemctl start snra-ministry
echo "  Service 'snra-ministry' started"

# ── Nginx reverse proxy ───────────────────────────────────────────────────────
echo "[6/7] Configuring Nginx..."
cat > /etc/nginx/sites-available/snra-ministry <<EOF
server {
    listen 80;
    server_name _;          # Accepts any hostname / IP on the intranet

    client_max_body_size 15M;

    location / {
        proxy_pass         http://127.0.0.1:5000;
        proxy_set_header   Host \$host;
        proxy_set_header   X-Real-IP \$remote_addr;
        proxy_set_header   X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_read_timeout 60;
    }

    # [SECURITY PARTNER]: add HTTPS block here with ministry TLS cert
    # listen 443 ssl;
    # ssl_certificate     /etc/ssl/snra/ministry.crt;
    # ssl_certificate_key /etc/ssl/snra/ministry.key;
}
EOF

ln -sf /etc/nginx/sites-available/snra-ministry /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl restart nginx
echo "  Nginx configured"

# ── Firewall ──────────────────────────────────────────────────────────────────
echo "[7/7] Configuring firewall..."
# [NETWORK ENGINEER]: adjust to actual intranet subnet
ufw allow from 192.168.1.0/24 to any port 80   comment "Intranet HTTP"
ufw allow from 192.168.1.0/24 to any port 443  comment "Intranet HTTPS"
ufw allow OpenSSH
ufw --force enable
echo "  Firewall: intranet subnet 192.168.1.0/24 allowed on 80/443"

# ── Permissions ───────────────────────────────────────────────────────────────
chown -R www-data:www-data /opt/snra/uploads /opt/snra/logs

echo ""
echo "============================================="
echo "  Setup complete!"
echo ""
echo "  Ministry server: http://192.168.1.10"
echo "  API health:      http://192.168.1.10/health"
echo ""
echo "  NEXT STEPS:"
echo "  1. Edit /opt/snra/ministry/.env"
echo "     - Set correct DATABASE_URL password"
echo "     - Set VERIFY_BASE_URL to this server's IP"
echo "  2. Restart: systemctl restart snra-ministry"
echo "  3. Run: python scripts/create_superadmin.py"
echo "  4. Set zone API keys in the database"
echo "============================================="
