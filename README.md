# Email Intelligence Pipeline

Multi-strategy ML pipeline for classifying, routing, and extracting structured data from Gmail at scale.

Built to process 16,000+ emails using a layered approach: regex pattern matching with confidence scoring, LDA/NMF topic modeling, TF-IDF keyword extraction, and confidence-based LLM escalation for low-certainty cases.

---

## Pipeline Overview

```
Gmail API
    │
    ▼
gmail_scanner.py          ← Fetch & store raw emails (SQLite)
    │
    ▼
classify_emails.py        ← Regex pattern classifier with confidence scoring
    │                        High confidence → extract directly
    │                        Low confidence → queue for LLM
    ▼
process_llm_queue.py      ← Ollama LLM reviews uncertain cases
    │
    ▼
extract_all_types.py      ← Extract structured records: payments, invoices, purchases, enrollments
    │
    ├── analyze_topics.py         ← LDA/NMF topic modeling on unclassified emails
    ├── extract_keywords.py       ← TF-IDF keyword extraction per email type
    ├── build_sender_profiles.py  ← Sender family clustering & behavioral profiles
    └── refine_subscriptions.py   ← LLM-assisted subscription normalization
```

---

## Features

- **Pattern-based classifier** (`classifier.py`) — 6 email categories (subscription, payment, invoice, purchase, enrollment, other) with regex keyword matching, sender domain matching, and confidence scoring
- **Confidence-based routing** — high-confidence emails classified directly; low-confidence routed to LLM queue
- **LLM escalation** — Ollama (local, self-hosted) reviews uncertain cases with structured JSON output
- **Topic modeling** — LDA and NMF discover hidden topics in unclassified "other" emails
- **TF-IDF extraction** — per-category keyword profiles for explainability
- **Sender profiling** — clusters sender families, detects behavioral patterns
- **Subscription normalization** — LLM cleans up extracted subscription records (name, category, icon)

---

## Setup

### 1. Gmail API credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Enable the **Gmail API**
3. Create OAuth 2.0 credentials (Desktop app)
4. Download `credentials.json` → save to `config/oauth_client.json`

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your Gmail address and paths
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Ollama (for LLM steps)

```bash
# Install Ollama: https://ollama.com
ollama pull qwen2.5:7b-instruct-q4_K_M
```

---

## Usage

Run the pipeline in order:

```bash
# Step 1: Fetch emails from Gmail
python gmail_scanner.py --days 365 --max-emails 5000

# Step 2: Pattern classify all unprocessed emails
python classify_emails.py

# Step 3: LLM review of low-confidence emails
python process_llm_queue.py --batch-size 50

# Step 4: Extract structured records by type
python extract_all_types.py

# Step 5: Topic modeling on remaining "other" emails
python analyze_topics.py

# Step 6: Keyword extraction per category
python extract_keywords.py

# Step 7: Build sender profiles
python build_sender_profiles.py

# Step 8: Refine subscription records
python refine_subscriptions.py
```

---

## Database Schema

All data is stored in a SQLite database (`email_intelligence.db`):

| Table | Description |
|-------|-------------|
| `raw_emails` | All fetched emails with classification labels |
| `email_accounts` | Tracked Gmail accounts |
| `email_analysis_queue` | Low-confidence emails pending LLM review |
| `subscriptions` | Extracted recurring service subscriptions |
| `transactions` | Extracted payment records |
| `invoices` | Extracted billing/invoice records |
| `purchases` | Extracted e-commerce orders |
| `registrations` | Extracted account enrollments |

---

## Classifier Categories

| Category | Description | Example signals |
|----------|-------------|-----------------|
| `subscription` | Recurring service billing | "renewal", "auto-renew", sender: netflix.com |
| `payment` | Money sent/received | "payment confirmation", "you paid", sender: paypal.com |
| `invoice` | Bills to pay | "amount due", "invoice", "balance due" |
| `purchase` | E-commerce orders | "order confirmation", "shipped", "tracking number" |
| `enrollment` | Account registrations | "welcome", "verify your email", "account created" |
| `other` | Everything else | Routed to topic modeling |

Confidence threshold: emails below 70% confidence are escalated to the LLM queue.

---

## Tech Stack

- **Python** 3.10+
- **Gmail API** — email ingestion
- **scikit-learn** — LDA, NMF, TF-IDF
- **SQLite** — local storage (no external DB required)
- **Ollama** — local LLM inference (qwen2.5, or any compatible model)
- **Regex** — pattern matching with confidence scoring

---

## License

MIT
