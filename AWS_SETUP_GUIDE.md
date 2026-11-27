# AWS Setup Guide (step by step, for beginners)

This guide deploys the project to an AWS account made with AWS's new sign-up (a **project**
on the Free plan). Projects for India are placed in the **Sydney region (ap-southeast-2)**,
and every service used here is available in it. Do the steps in order; each one depends on the one before.

| Step | What | Time |
|---|---|---|
| 0 | Account, region, budget alert | 20 min |
| 1 | IAM roles | 15 min |
| 2 | Security groups (firewalls) | 15 min |
| 3 | S3 bucket + upload the code | 10 min |
| 4 | RDS MySQL database | 15 min (+10 min waiting) |
| 5 | Lambda function | 20 min |
| 6 | Launch template + one test server | 30 min |
| 7 | Test the whole flow | 15 min |
| 8 | Load balancer + Auto Scaling | 40 min |
| 9 | CloudWatch alarms + email | 25 min |
| 10 | Auto Scaling demo | 20 min |
| 11 | Stop / clean up | 10 min |

Write down every name, ID and password you create in a notes file as you go.

---

## Step 0 – Before you start

1. **Account:** finish signup and stay on the **Free plan**. Usage comes out of your free
   credits. Never click "Upgrade plan".
2. **Region:** your project is fixed to **Sydney (ap-southeast-2)**. The console URL shows
   `region=ap-southeast-2`; if a service page ever shows another region, switch back to Sydney.
3. **Spend limit:** Console Home → **Manage projects** → your project → check its monthly spend
   limit. Keep it around **$20–30**: if the project hits the limit it is paused for the month,
   which would break a demo.
4. **Budget alert:** search "Budgets" → **Create budget** → *Use a template* → **Monthly cost budget**
   → amount `15` → your email → Create. You'll get an email before you reach the spend limit.
5. **Your teammate's access:** Console Home → **Manage team** → invite Anushka by email.

### What costs credits (approximate, Sydney)
| Resource | Approx. cost if left running | Tip |
|---|---|---|
| EC2 t3.micro | ~$0.27/day each | Set Auto Scaling to 0 when not working |
| Public IPv4 address | ~$0.12/day each | Goes away with the instance |
| RDS db.t4g.micro + 20 GB | ~$0.55/day | Stop it when not working |
| Application Load Balancer | ~$0.55/day | Create it near demo time, delete after |
| S3, Lambda, CloudWatch, SNS | a few cents | – |
| **NAT Gateway** | ~$1.2/day | **Never create one. This guide doesn't need it.** |

---

## Step 1 – IAM roles

Roles let AWS services call each other **without access keys in the code**.

### 1a. Role for the EC2 web servers: `disaster-ec2-role`
1. IAM → **Roles** → **Create role** → Trusted entity: **AWS service** → Use case: **EC2** → Next.
2. Search and tick **AmazonSSMManagedInstanceCore** (lets you open a terminal on the server from
   the browser, no SSH keys needed). Next.
3. Role name `disaster-ec2-role` → **Create role**.
4. Open the role → **Add permissions** → **Create inline policy** → **JSON** tab → paste this,
   replacing `disaster-alert-yourname-2026` with the bucket name you'll use in Step 3:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "IncidentPhotosAndAppCode",
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::disaster-alert-yourname-2026/*"
    },
    {
      "Sid": "InvokeIncidentProcessor",
      "Effect": "Allow",
      "Action": "lambda:InvokeFunction",
      "Resource": "arn:aws:lambda:ap-southeast-2:*:function:disaster-incident-processor"
    }
  ]
}
```
5. Policy name `disaster-ec2-access` → **Create policy**.

This is least privilege: the servers can only read/write objects in one bucket and call one function.

### 1b. Role for Lambda: `disaster-lambda-role`
1. IAM → Roles → Create role → AWS service → Use case: **Lambda** → Next.
2. Tick **AWSLambdaVPCAccessExecutionRole** (write logs to CloudWatch + connect inside the VPC to RDS).
3. Role name `disaster-lambda-role` → Create role.

📸 Screenshot both roles' Permissions tabs for your report.

---

## Step 2 – Security groups

Security groups are firewalls. We use the **default VPC** for everything.
EC2 → **Security Groups** → **Create security group** (VPC: the default one). Create these **in this order**:

| Name | Inbound rules | Why |
|---|---|---|
| `alb-sg` | HTTP, port 80, source `0.0.0.0/0` | Anyone can reach the load balancer |
| `web-sg` | HTTP, port 80, source **`alb-sg`** (start typing "sg-" and pick it)<br>HTTP, port 80, source **My IP** | Servers accept traffic only from the load balancer (plus you, for testing in Step 6) |
| `lambda-sg` | *(none)* | Lambda only makes outgoing connections |
| `db-sg` | MYSQL/Aurora, port 3306, source **`web-sg`**<br>MYSQL/Aurora, port 3306, source **`lambda-sg`** | Only the web servers and Lambda can reach the database |

Leave the outbound rules as default (all traffic allowed) on all four.

---

## Step 3 – S3 bucket and the app code

1. S3 → **Create bucket** → name e.g. `disaster-alert-yourname-2026` (must be unique worldwide,
   lowercase). Region Sydney. Keep **Block all public access** ON. Create.
2. Open the bucket → **Create folder** `deploy`.
3. Open `deploy` → **Upload** the project zip, then rename it to **`app.zip`**
   (or zip the `disaster-alert-system` folder yourself and name it `app.zip`).
   New servers download this file when they start.

Photos will appear later under `incidents/`. The bucket stays private; the app shows photos
through links that expire after one hour.

> Changed the code later? Upload a new `deploy/app.zip`, then in Auto Scaling use
> **Instance refresh** (or terminate the instances) so new servers pick it up.

---

## Step 4 – RDS MySQL database

1. RDS → **Create database** → **Standard create** (may be called *Full configuration*).
2. Engine: **MySQL** (default version is fine).
3. Templates: **Free tier**.
4. DB instance identifier: `disaster-db`. Master username: `admin`.
   Credentials management: **Self managed** → type a password (letters + numbers, avoid `@ / " '`).
   *Don't choose Secrets Manager; it costs extra.*
5. Instance class: **db.t4g.micro**. Storage: 20 GB, **untick storage autoscaling**.
6. Connectivity: **Don't connect to an EC2 compute resource**, VPC: default,
   **Public access: No**, VPC security group: **Choose existing** → remove `default`, add **`db-sg`**.
7. **Additional configuration** (scroll down, it's collapsed):
   - **Initial database name: `disasterdb`**
   - Backup retention: 1 day. Untick **Enhanced monitoring** and Performance Insights if shown.
8. **Create database**. It takes about 10 minutes. Continue with Step 5 meanwhile.
9. When the status is **Available**, open it and copy the **Endpoint**
   (like `disaster-db.abc123xyz.ap-southeast-2.rds.amazonaws.com`).

---

## Step 5 – Lambda function

1. Lambda → **Create function** → Author from scratch.
   - Name: **`disaster-incident-processor`** (exactly this, it matches the IAM policy)
   - Runtime: **Python 3.12** (or newer)
   - Change default execution role → **Use an existing role** → `disaster-lambda-role`
   - Create function.
2. **Code** tab → **Upload from** → **.zip file** → choose `aws_lambda/incident_processor.zip`
   from the project → Save. (Handler stays `lambda_function.lambda_handler`.)
3. **Configuration** → **General configuration** → Edit → Memory `256` MB, Timeout **15 sec** → Save.
4. **Configuration** → **Environment variables** → Edit → add:

| Key | Value |
|---|---|
| `DB_HOST` | your RDS endpoint |
| `DB_USER` | `admin` |
| `DB_PASSWORD` | your RDS password |
| `DB_NAME` | `disasterdb` |

5. **Configuration** → **VPC** → Edit → default VPC, tick **two or three subnets**,
   security group **`lambda-sg`** → Save (takes a minute).

Don't test it yet: the tables don't exist until the first server starts (Step 6).

---

## Step 6 – Launch template and a test server

### 6a. Prepare the user data script
Open `deploy/user_data.sh` in a text editor and fill in the **SETTINGS** block:
`BUCKET`, `SECRET_KEY` (any long random text, e.g. 40 random letters and digits),
`DB_HOST`, `DB_PASSWORD`, `S3_BUCKET` (same bucket) and the admin email/password you want.
Keep `LAMBDA_FUNCTION_NAME=disaster-incident-processor`.

### 6b. Create the launch template
EC2 → **Launch Templates** → **Create launch template**
- Name `disaster-web-lt`. Tick **Provide guidance to help me set up a template for EC2 Auto Scaling**.
- AMI: **Amazon Linux 2023** (64-bit x86).
- Instance type: **t3.micro**.
- Key pair: **Don't include** (you'll use Session Manager).
- Network settings: Subnet **Don't include**; Security groups: **`web-sg`**.
- **Advanced details**:
  - IAM instance profile: **`disaster-ec2-role`**
  - Metadata version: **V2 only (token required)**
  - **User data**: paste your edited `user_data.sh`
- Create launch template.

The default VPC's subnets give instances a public IP automatically; the server needs it to
download Python packages and to call Lambda.

### 6c. Launch one test server
Launch Templates → select `disaster-web-lt` → **Actions** → **Launch instance from template**
→ pick any subnet in the default VPC → Launch.

Wait **4–5 minutes** (it's installing everything), then open `http://<instance public IP>`
in your browser (http, not https). You should see the home page with sample data.

**If the page doesn't load**, open a terminal on the server: select the instance → **Connect**
→ **Session Manager** → Connect, then:
```bash
sudo tail -n 50 /var/log/disaster-app-setup.log     # setup progress / errors
sudo systemctl status disaster-app                  # is the app running?
sudo journalctl -u disaster-app -n 50               # app errors
```

---

## Step 7 – Test the whole flow

1. Lambda → your function → **Test** tab → paste the contents of `aws_lambda/test_event.json`
   → **Test**. Expected result: `"ok": true` and an `incident_id`.
2. On the website, **Report an incident** with a photo.
   The confirmation page shows a reference number and priority.
3. Sign in at `/login` → Control room → **Incidents** → your report should show
   **Processed by: lambda** and the photo should load.
4. S3 → your bucket → `incidents/` → the photo is there.
5. CloudWatch → **Log groups** → `/aws/lambda/disaster-incident-processor` → see "incident saved".
6. CloudWatch → **Metrics** → **All metrics** → **DisasterAlert** namespace → `IncidentsReported`,
   `CriticalIncidents` (metrics can take 2–3 minutes to appear the first time).

If a report shows **Processed by: app-fallback**, the server couldn't call Lambda (the report
was still saved directly). Check the function name, the EC2 role policy and `journalctl` output.

📸 Screenshots: home page, report form on a phone, confirmation page, dashboard, incident with photo,
S3 objects, Lambda test result, Lambda logs.

---

## Step 8 – Load balancer and Auto Scaling

### 8a. Target group
EC2 → **Target Groups** → Create
- Target type **Instances**, name `disaster-tg`, protocol HTTP port **80**, VPC default.
- Health check path: **`/health`**. Next → **don't register anything** → Create.

### 8b. Application Load Balancer
EC2 → **Load Balancers** → Create → **Application Load Balancer**
- Name `disaster-alb`, **Internet-facing**, IPv4.
- VPC default, tick **at least two** Availability Zones (all three is fine).
- Security group: remove `default`, add **`alb-sg`**.
- Listener HTTP:80 → forward to **`disaster-tg`**. Create.
- Copy its **DNS name** (like `disaster-alb-123456.ap-southeast-2.elb.amazonaws.com`).
  This is your app's public address from now on.

### 8c. Auto Scaling group
EC2 → **Auto Scaling Groups** → Create
1. Name `disaster-web-asg`, launch template `disaster-web-lt` (Latest). Next.
2. VPC default, select the **same subnets/AZs** as the load balancer. Next.
3. **Attach to an existing load balancer** → choose `disaster-tg`.
   Tick **Turn on Elastic Load Balancing health checks**. Health check grace period **300** seconds.
4. Group size: Desired **1**, Min **1**, Max **3**.
   Scaling: **Target tracking scaling policy** → Metric **Average CPU utilization**,
   Target value **50**, Instance warmup **300** seconds.
5. (Optional) add a notification to your SNS topic after Step 9. Create.

Now **terminate the test instance from Step 6** (EC2 → Instances → select it → Instance state →
Terminate). The Auto Scaling group starts its own instance. After ~5 minutes, the target group's
**Targets** tab shows it as **healthy** and `http://<ALB DNS name>` shows the site.

Then edit `web-sg` and **delete the "My IP" rule**: servers now accept traffic only through the
load balancer.

📸 Screenshots: ALB details, target group healthy targets, ASG details and scaling policy.

---

## Step 9 – CloudWatch alarms and email alerts

### 9a. Email topic
SNS → **Topics** → Create topic → Standard → name `disaster-alerts` → Create.
→ **Create subscription** → Protocol **Email** → your email → Create.
**Open the email and click "Confirm subscription".**

### 9b. Alarms (CloudWatch → Alarms → Create alarm → Select metric)
| Alarm name | Metric | Condition | Action |
|---|---|---|---|
| `critical-incident-reported` | DisasterAlert → **Metrics with no dimensions** → `CriticalIncidents`, statistic **Sum**, period **1 minute** | ≥ 1 | Email `disaster-alerts` |
| `web-high-cpu` | EC2 → **By Auto Scaling Group** → `disaster-web-asg` `CPUUtilization`, Average, 5 min | > 70 | Email |
| `lambda-errors` | Lambda → **By Function Name** → `disaster-incident-processor` `Errors`, Sum, 5 min | ≥ 1 | Email |
| `unhealthy-servers` | ApplicationELB → **Per AppELB, per TG Metrics** → `UnHealthyHostCount`, Maximum, 1 min | ≥ 1 | Email |

For "Treat missing data", choose **Treat missing data as good (not breaching threshold)**.

Test it: submit a **Critical** report on the website. Within ~2–3 minutes you get an alarm email.

### 9c. (Optional) CloudWatch dashboard
CloudWatch → **Dashboards** → Create `disaster-ops` → add line widgets for the ASG CPU,
`IncidentsReported`, Lambda invocations/errors and ALB `RequestCount`. Great for the report.

📸 Screenshots: alarms list, an alarm in "In alarm" state, the alert email, dashboard.

---

## Step 10 – Auto Scaling demo (elasticity)

Open EC2 → Auto Scaling Groups → `disaster-web-asg` → **Activity** and **Monitoring** tabs.

**Option A: simulate a traffic surge from your laptop**
```bash
python scripts/load_test.py http://<ALB DNS name> --minutes 10 --threads 40
```
It prints requests per second and which servers answered. Traffic alone may not push a
t3.micro past 50% CPU from a home connection; if it doesn't, use Option B.

**Option B: guaranteed CPU spike (fastest)**
EC2 → Instances → the running instance → Connect → **Session Manager**:
```bash
yes > /dev/null &  yes > /dev/null &     # keep both CPU cores at 100%
```
After 3–5 minutes the target-tracking alarm fires and Auto Scaling launches a **second instance**
(Activity tab). Once it's healthy, refresh the website a few times: the footer's
**"Served by i-…"** switches between instances. That's the load balancer at work.

Stop the load: `killall yes`. Auto Scaling removes the extra instance about 15 minutes later
(scale-in is deliberately slow).

Keep the demo short. t3 instances can use "unlimited" CPU bursting, which uses extra credits
if CPU stays high for hours.

📸 Screenshots: Activity history showing scale-out and scale-in, CPU graph, two healthy targets,
footer showing two different instance IDs.

---

## Step 11 – Stopping and cleaning up

**End of each work day**
- Auto Scaling group → Edit → Desired **0**, Min **0** (no servers run). Set back to 1/1/3 next time.
- RDS → `disaster-db` → Actions → **Stop temporarily**. (AWS restarts it automatically after
  7 days; stop it again if needed.)
- The load balancer keeps charging while it exists. If your demo is days away, delete it
  (and recreate with Step 8b later, attaching it to the ASG again).

**After the final evaluation, delete everything in this order**
1. Auto Scaling group (this terminates its instances)
2. Load balancer, then the target group
3. Launch template
4. RDS database (untick "final snapshot", tick the acknowledgement)
5. Lambda function
6. S3: **Empty** the bucket, then delete it
7. CloudWatch alarms and dashboard, SNS topic
8. Security groups (`db-sg`, `lambda-sg`, `web-sg`, `alb-sg`); if one won't delete, wait
   10 minutes for Lambda's network interfaces to disappear and try again
9. IAM roles `disaster-ec2-role`, `disaster-lambda-role`

Finally check **Billing → Bills** and **EC2 → Elastic IPs** to make sure nothing is left.

---

## Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| Browser can't open the instance IP | Use `http://` not `https://`; `web-sg` needs the HTTP rule from My IP; wait 5 minutes for setup |
| 502 / 503 from the load balancer | No healthy targets yet (wait for the 300 s grace period) or the app failed: check `/var/log/disaster-app-setup.log` |
| Setup log: `aws s3 cp` AccessDenied / 404 | Bucket name or `deploy/app.zip` path differs from user data, or the EC2 role policy has a different bucket name |
| App log: "Can't connect to MySQL server" | `DB_HOST` wrong, RDS not Available yet, or `db-sg` doesn't allow `web-sg` |
| Lambda test: "Task timed out" | Lambda not in the VPC, or `db-sg` doesn't allow `lambda-sg` |
| Lambda: "Table 'disasterdb.incidents' doesn't exist" | Start a server first (Step 6); it creates the tables |
| Lambda: "No module named pymysql" | You uploaded `lambda_function.py` instead of `incident_processor.zip` |
| Reports show "Processed by: app-fallback" | EC2 can't invoke Lambda: check the function name and the `lambda:InvokeFunction` statement |
| Photos don't show | EC2 role missing `s3:GetObject`/`s3:PutObject` for your bucket |
| "Use my location" shows a message | Browsers only share location on https sites; tap the map instead. (Adding HTTPS needs a domain name + AWS Certificate Manager on the load balancer.) |
| Signed out when the page moves to another server | Every server must have the same `SECRET_KEY`; they do if they all use the same launch template |

---

## Ideas to mention as future improvements
- HTTPS with a domain name and an ACM certificate on the load balancer.
- Store the database password in AWS Systems Manager Parameter Store instead of user data.
- RDS Multi-AZ for database high availability.
- SMS alerts to volunteers through SNS.
- Amazon Rekognition to check incident photos automatically.
