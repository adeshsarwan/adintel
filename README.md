# Google Ads Lab — Publisher Intelligence v1.2.5

Focused lifecycle-reporting update built on v1.2.4.

## What v1.2.5 adds

- Separates **observed in the latest scan** from **retained active within the grace period**.
- Reports new, re-observed, missing, retained-active, and inactive counts for creatives, landing pages, and topics.
- Uses **distinct local calendar scan dates** for evergreen evidence. Multiple scans on the same day do not create false longevity.
- Keeps v1.2.4 landing/creative relationship integrity unchanged.
- Adds `same_day_only_history` and per-topic `same_day_repeat_only` diagnostics.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
python3 main.py init-db
```

## Generate lifecycle reports

```bash
python3 main.py lifecycle-report \
  --advertiser-id AR02962269884995600385 \
  --timezone Asia/Kolkata \
  --output reports/lifecycle_content_v1_2_5.json
```

```bash
python3 main.py lifecycle-report \
  --advertiser-id AR14843291818312859649 \
  --timezone Asia/Kolkata \
  --output reports/lifecycle_h5_v1_2_5.json
```

## Important definitions

- `observed_in_latest_scan`: present in the latest ingested scan.
- `retained_active_from_history`: absent from the latest scan but still inside the three-missing-scan grace period.
- `active_within_grace_period`: master record status, not the number visible in the latest capped Google result set.
- `evergreen_score_v2`: persistence evidence only; it does not prove spend, conversions, or revenue.

## Current scope

This repository contains the Publisher Intelligence post-scan layer. It stores immutable live evidence for landing pages and creatives, derives content-arbitrage and H5 topics, maintains relationship integrity, and reports lifecycle/persistence metrics across scans.
