#!/usr/bin/env python3
"""
Sender-level membership/subscription classifier.

Groups raw_emails by sender, applies heuristic rules to assign a
membership_type, and writes results to the sender_profiles table in
email_intelligence.db.

membership_type values:
  paid_membership   — confirmed recurring paid service (Netflix, Spotify…)
  free_account      — registered account, no cost (GitHub free…)
  recurring_bill    — utility/insurance/internet (Spectrum, GEICO, AAA…)
  newsletter        — marketing/digest, not a subscription
  transaction_alert — bank/payment processor alerts (PayPal, Amex, Chase…)
  unknown           — needs manual review

Run:
  python3 scripts/email_intelligence/build_sender_profiles.py
  python3 scripts/email_intelligence/build_sender_profiles.py --reclassify
  python3 scripts/email_intelligence/build_sender_profiles.py --min-emails 2 --show
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "data" / "email_intelligence.db"

# ---------------------------------------------------------------------------
# Heuristic rule sets  (all lowercase, matched against sender_email domain or
# sender_name, and against subject keywords aggregated per sender)
# ---------------------------------------------------------------------------

TRANSACTION_ALERT_DOMAINS = {
    "paypal.com", "paypal.com.hk",
    "chase.com", "alertsp.chase.com",
    "americanexpress.com", "member.americanexpress.com",
    "info15.citi.com", "info6.citi.com", "citi.com",
    "wellsfargo.com",
    "robinhood.com",
    "sofi.com", "r.sofi.com", "daily.sofi.com",
    "venmo.com",
    "discover.com",
    "capitalone.com",
    "synchronybank.com",
    "revspringinc.com",  # medical billing processor
    "xpress-pay.com",   # utility billing
    "finance.nyc.gov",  # NYC gov
    "paytrace.com",
    "bluesnap.com",
}

# Emails to exclude entirely (self-emails, internal)
EXCLUDE_SENDERS = {
    os.environ.get("GMAIL_ADDRESS", "your@gmail.com"),
    "user@example.com",
}

# LinkedIn: only billing email is a real paid membership — all others are newsletter
LINKEDIN_BILLING_SENDERS = {"billing-noreply@linkedin.com"}
LINKEDIN_NEWSLETTER_PATTERNS = [
    r"newsletters-noreply@linkedin\.com",
    r"jobalerts-noreply@linkedin\.com",
    r"jobs-listings@linkedin\.com",
    r"jobs-noreply@linkedin\.com",
    r"invitations@linkedin\.com",
    r"editors-noreply@linkedin\.com",
    r"inmail@linkedin\.com",
    r"hit-reply@linkedin\.com",
]

NEWSLETTER_DOMAINS = {
    "emdeals.michaels.com", "email.michaels.com",
    "email.bananarepublic.com",
    "email.ihop.com",
    "official.pandora.net",
    "em.samsclub.com",
    "email.e.raymourflanigan.com", "e.raymourflanigan.com",
    "news.edmmarket.shein.com", "shein.com",
    "americas.comm.dell.com",
    "email.irobot.com", "marketing.irobot.com",
    "email.loyalty.redrobin.com", "loyalty.redrobin.com",
    "innovations.samsungusa.com",
    "microcenterinsider.com",
    "qns.com",          # Queens neighborhood news
    "washingtonpost.com",
    "thedailyrip.stocktwits.com",
    "stocktwits.com",
    "email.wayfair.com", "editor.members.wayfair.com", "members.wayfair.com",
    "mail.kohls.com", "kohls.com",
    "email.wcs.org", "em.wcs.org",  # Wildlife Conservation Society newsletter
    "email.gap.com",
    "email.oldnavy.com",
    "sherwood.news",        # Snacks by Robinhood — financial newsletter
    "wpbeginner.com",       # WordPress tutorial blog
    "support@wpbeginner.com",
    "emails.gamestop.com",  # GameStop rewards/marketing
    "m.sofi.org",           # SoFi Foundation/events — not a subscription
}

NEWSLETTER_SENDER_PATTERNS = [
    r"^newsletter@", r"^news@", r"^marketing@", r"^promotions@",
    r"^deals@", r"^offers@", r"^digest@", r"^noreply@.*newsletter",
    r"^info@em\.", r"^editor@",
]

RECURRING_BILL_DOMAINS = {
    "spectrumemails.com", "exchange.spectrum.com",
    "email1.geico.com", "geico.com",
    "confirm.northeast.aaa.com", "email.northeast.aaa.com",
    "mail.northeast.aaa.com", "mmail.northeast.aaa.com",
    "pseg.com",
    "conedison.com",
    "revspringinc.com",
    "xpress-pay.com",
    "practicemailer.com",   # medical/dental billing
    "daxko.com",            # gym management billing
    "daxkoengage.com",      # YMCA / gym engagement arm
    "customer.verizon.com", # Verizon phone bill
    "verizon.com",
    "emails.homesite.com",  # GEICO home insurance variant
}

PAID_MEMBERSHIP_DOMAINS = {
    "netflix.com", "email.netflix.com",
    "spotify.com",
    "hulu.com",
    "disneyplus.com", "mail.disneyplus.com",
    "primevideo.com",
    "hbo.com", "max.com",
    "peacocktv.com",
    "paramountplus.com",
    "tm.openai.com", "openai.com",
    "github.com", "noreply@github.com",
    "1password.com",
    "surfshark.com", "info.surfshark.com",
    "nordvpn.com",
    "info.surfshark.com",
    "ancestry.com", "email.ancestry.com",
    "wondershare.com", "mail-service.wondershare.com",
    "quicken.com",
    "adobe.com",
    "dropbox.com",
    "icloud.com",
    "asuswebstorage.com",
    "newsdemon.com",
    "sling.com",
    "battle.net",  # Blizzard / WoW
    "iqsworks.com",  # practice management software
    "wpfactory.com",
    "canva.com",
    "linkedin.com", "e.linkedin.com", "email.linkedin.com",
    "trx.mail2.disneyplus.com",   # Disney+ transactional variant
}

FREE_ACCOUNT_DOMAINS = {
    "github.com",   # may be free tier
    "developers.google.com", "googledevelopers-noreply@google.com",
    "discord.com",
    "reddit.com",
    "twitch.tv",
}

# Domains that are Google Play pass-throughs — skip, too noisy
SKIP_DOMAINS = {
    "googleplay-noreply@google.com",
    "noreply@google.com",
}

# Nintendo — paid (Nintendo Online)
PAID_MEMBERSHIP_SENDER_PATTERNS = [
    r"accounts\.nintendo\.com",
    r"nintendo\.net",
    r"mybrightwheel\.com",   # daycare — recurring paid
]

# Subject keyword sets
COST_PATTERN = re.compile(r"\$\s*\d+[\.,]\d{2}|\d+[\.,]\d{2}\s*(USD|usd)")


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS sender_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_email TEXT NOT NULL UNIQUE,
    sender_name  TEXT,

    -- Aggregated stats
    email_count      INTEGER DEFAULT 0,
    sub_count        INTEGER DEFAULT 0,  -- emails classified as subscription
    pay_count        INTEGER DEFAULT 0,  -- emails classified as payment
    inv_count        INTEGER DEFAULT 0,  -- emails classified as invoice

    -- Classification
    membership_type  TEXT NOT NULL DEFAULT 'unknown',
    -- paid_membership | free_account | recurring_bill | newsletter
    -- transaction_alert | unknown

    -- Best-guess service info (can be manually overridden)
    service_name     TEXT,
    estimated_cost   REAL DEFAULT 0.0,
    cost_frequency   TEXT DEFAULT 'monthly',
    confidence       REAL DEFAULT 0.5,
    notes            TEXT,

    -- Workflow
    reviewed         INTEGER DEFAULT 0,  -- 0=auto, 1=human-reviewed
    import_to_memberships INTEGER DEFAULT 0,  -- 1=include in next import

    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------

@dataclass
class SenderRow:
    sender_email: str
    sender_name: str
    email_count: int
    sub_count: int
    pay_count: int
    inv_count: int
    sample_subjects: list[str] = field(default_factory=list)


def _domain(email: str) -> str:
    return email.split("@")[-1].lower().strip() if "@" in email else email.lower().strip()


def _matches_pattern(email: str, patterns: list[str]) -> bool:
    e = email.lower()
    return any(re.search(p, e) for p in patterns)


def _has_cost_in_subjects(subjects: list[str]) -> bool:
    return any(COST_PATTERN.search(s or "") for s in subjects)


def classify(row: SenderRow) -> tuple[str, float, str]:
    """Returns (membership_type, confidence, notes)."""
    email = row.sender_email.lower()
    dom = _domain(email)

    # Hard skips
    if email in SKIP_DOMAINS or dom in SKIP_DOMAINS:
        return "newsletter", 0.9, "Google Play pass-through — skip"

    # LinkedIn — surgical: only billing address is paid, rest are newsletter
    if "linkedin" in dom:
        if email in LINKEDIN_BILLING_SENDERS:
            return "paid_membership", 0.88, "LinkedIn billing address"
        if _matches_pattern(email, LINKEDIN_NEWSLETTER_PATTERNS):
            return "newsletter", 0.90, "LinkedIn newsletter/alerts — not a paid membership"
        return "newsletter", 0.75, "LinkedIn sender — likely newsletter/notification"

    # Transaction alerts — highest priority
    if dom in TRANSACTION_ALERT_DOMAINS:
        return "transaction_alert", 0.95, "Known financial/payment processor domain"

    # Newsletters — known domains
    if dom in NEWSLETTER_DOMAINS:
        return "newsletter", 0.95, "Known marketing/newsletter domain"

    # Newsletter sender patterns (newsletter@, marketing@, etc.)
    if _matches_pattern(email, NEWSLETTER_SENDER_PATTERNS):
        return "newsletter", 0.85, "Sender address matches newsletter pattern"

    # Recurring bills
    if dom in RECURRING_BILL_DOMAINS:
        return "recurring_bill", 0.90, "Known utility/insurance/service bill domain"

    # Paid membership — known domains
    if dom in PAID_MEMBERSHIP_DOMAINS:
        has_cost = _has_cost_in_subjects(row.sample_subjects)
        conf = 0.92 if has_cost else 0.80
        return "paid_membership", conf, "Known paid subscription domain"

    # Paid membership — sender patterns (Nintendo, Brightwheel, etc.)
    if _matches_pattern(email, PAID_MEMBERSHIP_SENDER_PATTERNS):
        return "paid_membership", 0.88, "Matches paid membership sender pattern"

    # Free account domains
    if dom in FREE_ACCOUNT_DOMAINS:
        return "free_account", 0.80, "Known free-tier service"

    # Heuristic: mostly payment/invoice emails → transaction alert
    total = row.email_count or 1
    pay_ratio = (row.pay_count + row.inv_count) / total
    if pay_ratio > 0.5 and row.email_count >= 5:
        return "transaction_alert", 0.75, f"High payment ratio ({pay_ratio:.0%})"

    # Heuristic: at least one subscription-classified email + cost in subjects
    if row.sub_count >= 1 and _has_cost_in_subjects(row.sample_subjects):
        return "paid_membership", 0.65, "Subscription email + cost detected in subjects"

    if row.sub_count >= 1:
        return "free_account", 0.55, "Subscription email detected, no cost found"

    return "unknown", 0.40, "No rule matched — needs manual review"


def _derive_service_name(sender_name: str, sender_email: str) -> str:
    """Best-effort clean service name from sender metadata."""
    if sender_name and sender_name.strip():
        # Strip common suffixes like "noreply", "no-reply", "alerts"
        name = sender_name.strip()
        name = re.sub(r"\b(noreply|no.reply|alerts?|info|support|billing|team)\b", "", name, flags=re.I)
        name = re.sub(r"\s+", " ", name).strip(" -–")
        if name:
            return name
    dom = _domain(sender_email)
    # Drop subdomain noise, take root domain label
    parts = dom.split(".")
    # Find meaningful part — skip generic prefixes
    skip = {"mail", "email", "em", "info", "noreply", "no-reply", "news", "alerts"}
    for part in parts:
        if part not in skip and len(part) > 2:
            return part.capitalize()
    return dom


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run(db_path: Path, min_emails: int, reclassify: bool, show: bool) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute(CREATE_TABLE)
    conn.commit()

    # Remove any previously inserted excluded senders
    for ex in EXCLUDE_SENDERS:
        conn.execute("DELETE FROM sender_profiles WHERE sender_email = ?", (ex,))
    conn.commit()

    # Fetch per-sender aggregates + sample subjects
    rows = conn.execute("""
        SELECT
            sender_email,
            MAX(sender_name) AS sender_name,
            COUNT(*) AS email_count,
            SUM(CASE WHEN email_type = 'subscription' THEN 1 ELSE 0 END) AS sub_count,
            SUM(CASE WHEN email_type = 'payment'      THEN 1 ELSE 0 END) AS pay_count,
            SUM(CASE WHEN email_type = 'invoice'      THEN 1 ELSE 0 END) AS inv_count,
            GROUP_CONCAT(subject, '|||') AS subjects_blob
        FROM raw_emails
        WHERE sender_email IS NOT NULL AND TRIM(sender_email) != ''
        GROUP BY sender_email
        HAVING email_count >= ?
        ORDER BY email_count DESC
    """, (min_emails,)).fetchall()

    inserted = updated = skipped = 0
    counts: dict[str, int] = {}

    for r in rows:
        sender_email = r["sender_email"].strip().lower()

        # Skip self-emails and internal addresses
        if sender_email in EXCLUDE_SENDERS:
            continue

        subjects = (r["subjects_blob"] or "").split("|||")[:20]

        sr = SenderRow(
            sender_email=sender_email,
            sender_name=r["sender_name"] or "",
            email_count=r["email_count"],
            sub_count=r["sub_count"],
            pay_count=r["pay_count"],
            inv_count=r["inv_count"],
            sample_subjects=subjects,
        )

        mtype, conf, notes = classify(sr)
        service_name = _derive_service_name(sr.sender_name, sender_email)

        # Should this be imported to memberships?
        auto_import = 1 if mtype in ("paid_membership", "free_account", "recurring_bill") else 0

        existing = conn.execute(
            "SELECT id, reviewed FROM sender_profiles WHERE sender_email = ?",
            (sender_email,)
        ).fetchone()

        if existing:
            if reclassify or not existing["reviewed"]:
                conn.execute("""
                    UPDATE sender_profiles SET
                        sender_name=?, email_count=?, sub_count=?, pay_count=?, inv_count=?,
                        membership_type=?, service_name=?, confidence=?, notes=?,
                        import_to_memberships=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE sender_email=?
                """, (
                    sr.sender_name, sr.email_count, sr.sub_count, sr.pay_count, sr.inv_count,
                    mtype, service_name, conf, notes, auto_import,
                    sender_email,
                ))
                updated += 1
            else:
                skipped += 1
        else:
            conn.execute("""
                INSERT INTO sender_profiles
                    (sender_email, sender_name, email_count, sub_count, pay_count, inv_count,
                     membership_type, service_name, confidence, notes, import_to_memberships)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (
                sender_email, sr.sender_name, sr.email_count, sr.sub_count, sr.pay_count, sr.inv_count,
                mtype, service_name, conf, notes, auto_import,
            ))
            inserted += 1

        counts[mtype] = counts.get(mtype, 0) + 1

    conn.commit()

    print(f"\n=== Sender Profile Build Complete ===")
    print(f"  Senders processed : {len(rows)}")
    print(f"  Inserted          : {inserted}")
    print(f"  Updated           : {updated}")
    print(f"  Skipped (reviewed): {skipped}")
    print(f"\n--- Classification breakdown ---")
    for t, n in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {t:<20} {n}")

    if show:
        print(f"\n--- Candidates to import into memberships ---")
        rows2 = conn.execute("""
            SELECT sender_email, service_name, membership_type, confidence,
                   estimated_cost, cost_frequency, email_count, notes
            FROM sender_profiles
            WHERE import_to_memberships = 1
            ORDER BY membership_type, confidence DESC
        """).fetchall()
        for r2 in rows2:
            print(f"  [{r2['membership_type']:<18}] {r2['service_name']:<30} "
                  f"conf={r2['confidence']:.2f}  emails={r2['email_count']}  "
                  f"({r2['sender_email']})")

    conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Build sender-level membership profiles from email_intelligence.db")
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--min-emails", type=int, default=2, help="Min emails per sender (default: 2)")
    parser.add_argument("--reclassify", action="store_true", help="Re-run classifier even on reviewed rows")
    parser.add_argument("--show", action="store_true", help="Print import candidates after building")
    args = parser.parse_args()

    run(Path(args.db), args.min_emails, args.reclassify, args.show)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
