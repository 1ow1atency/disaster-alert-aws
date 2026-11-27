#!/bin/bash
# =====================================================================
#  EC2 USER DATA - paste this whole file into the Launch Template
#  (Advanced details -> User data). Every new EC2 instance, including
#  the ones Auto Scaling starts during a traffic surge, runs it once at
#  boot and sets itself up automatically:
#    1. downloads the app from S3          4. creates tables (first time)
#    2. installs Python packages           5. starts the web server on port 80
#    3. writes the settings file
#  Setup log on the instance: /var/log/disaster-app-setup.log
#
#  >>> EDIT THE VALUES IN THE "SETTINGS" BLOCK BEFORE PASTING <<<
# =====================================================================
set -euxo pipefail
exec > /var/log/disaster-app-setup.log 2>&1

# ----------------------------- SETTINGS ------------------------------
REGION="ap-southeast-2"
BUCKET="disaster-alert-yourname-2026"          # your S3 bucket name
APP_ZIP_KEY="deploy/app.zip"                    # where you uploaded the code
SEED_DEMO="yes"                                 # "yes" adds sample data once

cat > /etc/disaster-app.env <<'ENVFILE'
SECRET_KEY=paste-a-long-random-string-here
DB_HOST=your-db.xxxxxxxxxx.ap-southeast-2.rds.amazonaws.com
DB_PORT=3306
DB_USER=admin
DB_PASSWORD=your-rds-password
DB_NAME=disasterdb
AWS_REGION=ap-southeast-2
S3_BUCKET=disaster-alert-yourname-2026
LAMBDA_FUNCTION_NAME=disaster-incident-processor
ADMIN_EMAIL=admin@disaster.local
ADMIN_PASSWORD=ChangeMe@123
ENVFILE
# ---------------------------------------------------------------------

chown root:ec2-user /etc/disaster-app.env
chmod 640 /etc/disaster-app.env

dnf install -y python3.11 python3.11-pip unzip

# 1. Download and unpack the code (works whether or not the zip has a top folder)
rm -rf /opt/app-src /opt/disaster-app
mkdir -p /opt/app-src
aws s3 cp "s3://${BUCKET}/${APP_ZIP_KEY}" /tmp/app.zip --region "$REGION"
unzip -q -o /tmp/app.zip -d /opt/app-src
SRC_DIR=$(dirname "$(find /opt/app-src -maxdepth 3 -name app.py | head -n 1)")
mv "$SRC_DIR" /opt/disaster-app
rm -rf /opt/app-src /tmp/app.zip

# 2. Python packages in a virtual environment
cd /opt/disaster-app
python3.11 -m venv venv
venv/bin/pip install --upgrade pip --quiet
venv/bin/pip install -r requirements.txt --quiet
chown -R ec2-user:ec2-user /opt/disaster-app

# 3 + 4. Create tables / first admin (safe to run on every instance)
RUN_AS_APP="cd /opt/disaster-app && set -a && source /etc/disaster-app.env && set +a"
sudo -u ec2-user bash -c "$RUN_AS_APP && venv/bin/flask --app app init-db"
if [ "$SEED_DEMO" = "yes" ]; then
  sudo -u ec2-user bash -c "$RUN_AS_APP && venv/bin/flask --app app seed-demo" || true
fi

# 5. Run the app as a service (restarts automatically, starts on reboot)
cp deploy/disaster-app.service /etc/systemd/system/disaster-app.service
systemctl daemon-reload
systemctl enable --now disaster-app
echo "Setup finished"
