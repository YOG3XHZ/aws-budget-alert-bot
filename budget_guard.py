"""AWS Budget Guard - Day 4
Fetches month-to-date AWS cost, flags idle EC2 instances, and sends a
summary to Telegram.

Local run : reads TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID from a .env file.
On Lambda : reads the token from SSM Parameter Store (TOKEN_PARAM) and the
            chat ID / limits from Lambda environment variables.
"""
import json
import os
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import boto3


def load_env_file():
    """Load KEY=VALUE lines from a .env file next to this script, if present."""
    env_path = Path(__file__).with_name(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()
MONTHLY_LIMIT = float(os.environ.get("MONTHLY_LIMIT", "5.0"))  # USD
TOKEN_PARAM = os.environ.get("TOKEN_PARAM", "/budget-guard/telegram-token")
EC2_REGIONS = [r.strip() for r in os.environ.get("EC2_REGIONS", "ap-south-1,us-east-1").split(",") if r.strip()]
IDLE_DAYS = int(os.environ.get("IDLE_DAYS", "3"))
IDLE_CPU_PERCENT = float(os.environ.get("IDLE_CPU_PERCENT", "5"))


def get_bot_token():
    """Use the env var if set (local), otherwise fetch from SSM (Lambda)."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if token:
        return token
    ssm = boto3.client("ssm")
    resp = ssm.get_parameter(Name=TOKEN_PARAM, WithDecryption=True)
    return resp["Parameter"]["Value"]


def get_month_to_date_cost():
    """Return (total, {service: cost}) for the current month."""
    ce = boto3.client("ce", region_name="us-east-1")  # Cost Explorer lives here
    today = date.today()
    start = today.replace(day=1)
    end = today + timedelta(days=1)  # End date is exclusive

    resp = ce.get_cost_and_usage(
        TimePeriod={"Start": start.isoformat(), "End": end.isoformat()},
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )

    by_service = {}
    for period in resp["ResultsByTime"]:
        for group in period["Groups"]:
            service = group["Keys"][0]
            amount = float(group["Metrics"]["UnblendedCost"]["Amount"])
            by_service[service] = by_service.get(service, 0.0) + amount

    return round(sum(by_service.values()), 2) + 0.0, by_service


def find_idle_ec2():
    """Return (running_count, idle_list, errors) across EC2_REGIONS.

    An instance is idle if its average CPU over IDLE_DAYS is below
    IDLE_CPU_PERCENT. Instances with no CloudWatch data yet are skipped.
    """
    running = 0
    idle = []
    errors = []
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=IDLE_DAYS)

    for region in EC2_REGIONS:
        try:
            ec2 = boto3.client("ec2", region_name=region)
            cw = boto3.client("cloudwatch", region_name=region)
            pages = ec2.get_paginator("describe_instances").paginate(
                Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
            )
            for page in pages:
                for reservation in page["Reservations"]:
                    for inst in reservation["Instances"]:
                        running += 1
                        # Skip instances younger than the idle window
                        if inst["LaunchTime"] > start:
                            continue
                        stats = cw.get_metric_statistics(
                            Namespace="AWS/EC2",
                            MetricName="CPUUtilization",
                            Dimensions=[{"Name": "InstanceId", "Value": inst["InstanceId"]}],
                            StartTime=start,
                            EndTime=now,
                            Period=86400,
                            Statistics=["Average"],
                        )
                        points = [p["Average"] for p in stats["Datapoints"]]
                        if not points:
                            continue
                        avg = sum(points) / len(points)
                        if avg < IDLE_CPU_PERCENT:
                            idle.append((inst["InstanceId"], region, avg))
        except Exception as exc:  # keep the cost report alive if EC2 check fails
            errors.append(f"{region}: {type(exc).__name__}")
    return running, idle, errors


def build_message(total, by_service, running, idle, errors):
    pct = (total / MONTHLY_LIMIT) * 100 if MONTHLY_LIMIT else 0
    status = "OK" if pct < 80 else "WARNING" if pct < 100 else "OVER LIMIT"
    lines = [
        f"AWS Budget Guard [{status}]",
        f"Spent ${total:.2f} of ${MONTHLY_LIMIT:.2f} ({pct:.0f}%) this month",
    ]
    top = sorted(by_service.items(), key=lambda kv: kv[1], reverse=True)[:5]
    top = [(s, c) for s, c in top if c >= 0.01]
    if top:
        lines += ["", "Top services:"] + [f"- {s}: ${c:.2f}" for s, c in top]

    lines += ["", f"EC2: {running} running"]
    if idle:
        lines.append(f"Idle for {IDLE_DAYS}+ days (CPU < {IDLE_CPU_PERCENT:g}%):")
        lines += [f"- {iid} ({region}) avg CPU {avg:.1f}%" for iid, region, avg in idle]
    elif running:
        lines.append("No idle instances found")
    if errors:
        lines.append("EC2 check problems: " + ", ".join(errors))
    return "\n".join(lines)


def send_telegram(text):
    token = get_bot_token()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not chat_id:
        raise RuntimeError("Missing TELEGRAM_CHAT_ID (set it in .env or Lambda env vars).")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10) as r:
        return r.status


def lambda_handler(event=None, context=None):
    total, by_service = get_month_to_date_cost()
    running, idle, errors = find_idle_ec2()
    message = build_message(total, by_service, running, idle, errors)
    status = send_telegram(message)
    print(json.dumps({"total": total, "running": running, "idle": len(idle), "telegram_status": status}))
    return {"statusCode": 200, "body": message}


if __name__ == "__main__":
    print(lambda_handler()["body"])