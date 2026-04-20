#!/usr/bin/env python3
"""
LLM Queue Processor
Uses Ollama (Qwen 2.5 7B) to classify low-confidence emails

Uses local _core helpers for:
- Database connections (auto commit/rollback)
- Logging (centralized)  
- Paths (centralized registry)
"""

import sys
from pathlib import Path

# Add base dir to path
BASE_DIR = Path(__file__).parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

# Use MCP core utilities
from _core import (
    get_db_connection,
    get_script_logger,
    DB_EMAIL_INTELLIGENCE
)

# Get logger
logger = get_script_logger(__name__)

# NOTE: Database connections use context manager
# Original pattern: conn = sqlite3.connect(DB_PATH)
# New pattern: with get_db_connection("email_intelligence") as conn:
# For classes, you may need to refactor to use context managers
LLM Queue Processor
Uses Ollama (Qwen 2.5 7B) to classify low-confidence emails
"""

import os
import sys
import json
import sqlite3
import requests
from datetime import datetime
from typing import Dict, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
DB_PATH = os.path.join(BASE_DIR, 'data', 'email_intelligence.db')

# Ollama API endpoint
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen2.5:7b-instruct-q4_K_M"  # Fast 4-bit model


CLASSIFICATION_PROMPT = """You are an email financial intelligence classifier for a personal finance tracking system.

Your job is to identify ACTUAL financial transactions and services, NOT marketing emails or promotional offers.

IMPORTANT: Many financial emails (banks, credit cards) only include a link to view details online. In these cases, rely heavily on SUBJECT LINE and SENDER DOMAIN for classification.

CLASSIFICATION RULES:

1. **subscription** - ONLY if this is about an ACTIVE recurring service you are already paying for OR using
   - Examples: "Your Netflix subscription renewed", "Spotify Premium charge", "Google One storage payment"
   - ALSO includes: "AWS Free Tier limit alert" (you're using AWS services)
   - Keywords: "subscription", "renewed", "auto-pay", "recurring", "membership"

2. **payment** - ONLY if this is a CONFIRMATION of a payment that ALREADY HAPPENED
   - Examples: "Payment received", "Thank you for your payment", "Payment confirmation"
   - Keywords: "payment received", "payment confirmation", "thank you for your payment"

3. **purchase** - ONLY if this is an ORDER CONFIRMATION with tracking/order number
   - Examples: "Your Amazon order #123 has shipped", "Order confirmed: Nike shoes"
   - Keywords: "order", "shipped", "tracking", "delivery", "confirmation"
   - NOT marketing like "Shop our sale"

4. **invoice** - ONLY if this is a BILL TO BE PAID with amount due and due date
   - Examples: "Your electric bill is ready", "Statement available: $150 due Nov 30", "Minimum payment due alert"
   - Keywords: "statement", "bill", "due", "payment due", "minimum payment", "balance"
   - Sender domains: citi.com, chase.com, wellsfargo.com, electric/utility companies
   - CRITICAL: "Minimum Payment due" is ALWAYS an invoice, even with minimal body

5. **enrollment** - Account creation, registration confirmation, welcome emails, email verification
   - Examples: "Welcome to GitHub", "Verify your email address", "Account created", "Confirm your email"
   - Keywords: "verify", "confirm email", "welcome", "account created", "registration"
   - This is IMPORTANT for tracking your email footprint

6. **other** - ANYTHING that is marketing, promotional, spam, or not financial
   - Examples: "Save 50% today!", "Black Friday sale", "New deals available", "Shop now"
   - Keywords: "sale", "deal", "save", "discount", "offer", "limited time", "shop now"

DECISION PROCESS:
1. Check subject line for strong keywords (minimum payment, statement ready, order shipped)
2. Check sender domain (amazonaws.com, citi.com, paypal.com are legitimate services)
3. If body is minimal but subject+sender are clear → trust them
4. If promotional language ("save", "deal", "sale") → classify as "other"

Email Details:
Subject: {subject}
From: {sender}
Date: {date}
Body: {body}

Respond with ONLY valid JSON:
{{
  "email_type": "subscription|payment|purchase|invoice|enrollment|other",
  "confidence": 0.85,
  "service_name": "Service Name or Unknown",
  "cost_amount": 0.0,
  "cost_frequency": "monthly|annual|one-time|unknown",
  "reasoning": "Brief explanation focusing on which keywords/sender triggered this classification"
}}"""


class OllamaClassifier:
    """LLM-based email classifier using Ollama"""
    
    def __init__(self, ollama_url=OLLAMA_URL, model=MODEL):
        self.ollama_url = ollama_url
        self.model = model
        self.db_path = DB_PATH
    
    def classify_email(self, email_data: Dict) -> Optional[Dict]:
        """Classify email using LLM"""
        
        # Build prompt
        body_preview = (email_data.get('body_text', '') or '')[:800]  # First 800 chars for context
        
        prompt = CLASSIFICATION_PROMPT.format(
            subject=email_data['subject'],
            sender=email_data['sender'],
            date=email_data['email_date'],
            body=body_preview
        )
        
        # Call Ollama
        try:
            response = requests.post(
                self.ollama_url,
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",  # Request JSON output
                    "options": {
                        "temperature": 0.2,      # Low temperature for consistency
                        "top_k": 40,             # Match your OpenWebUI settings
                        "top_p": 0.9,
                        "repeat_last_n": 64,
                        "repeat_penalty": 1.1,
                        "num_ctx": 8192,         # Context window
                        "num_thread": 6,         # CPU threads
                        "num_gpu": 256           # GPU layers
                    }
                },
                timeout=30
            )
            
            if response.status_code != 200:
                print(f"   ❌ Ollama error: {response.status_code}")
                return None
            
            result = response.json()
            response_text = result.get('response', '{}')
            
            # Parse JSON response
            try:
                classification = json.loads(response_text)
                return classification
            except json.JSONDecodeError:
                print(f"   ⚠️  Invalid JSON from LLM: {response_text[:100]}")
                return None
        
        except requests.exceptions.RequestException as e:
            print(f"   ❌ Request error: {e}")
            return None
    
    def process_queue(self, batch_size: int = 100, max_batches: int = None):
        """Process emails from the queue"""
        
        print("=" * 70)
        print("🤖 LLM Queue Processor (Ollama + Qwen 2.5 7B)")
        print("=" * 70)
        print(f"Model: {self.model}")
        print(f"Endpoint: {self.ollama_url}")
        print(f"Database: {self.db_path}\n")
        
        # Check Ollama availability
        try:
            test_response = requests.get("http://localhost:11434/api/tags", timeout=5)
            if test_response.status_code == 200:
                print("✅ Ollama is running\n")
            else:
                print("❌ Ollama not responding")
                return
        except:
            print("❌ Cannot connect to Ollama")
            return
        
        conn = get_db_connection("email_intelligence").__enter__()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Get queue count
        cursor.execute('SELECT COUNT(*) as total FROM raw_emails WHERE needs_review = 1')
        total_queue = cursor.fetchone()['total']
        print(f"📋 Queue size: {total_queue} emails\n")
        
        if total_queue == 0:
            print("✅ Queue is empty!")
            conn.close()
            return
        
        processed = 0
        classified = 0
        skipped = 0
        batch_count = 0
        
        while True:
            # Get batch
            cursor.execute('''
                SELECT id, subject, sender_email, sender_name, body_text, email_date, email_type
                FROM raw_emails
                WHERE needs_review = 1
                LIMIT ?
            ''', (batch_size,))
            
            emails = cursor.fetchall()
            
            if not emails:
                break
            
            batch_count += 1
            print(f"📦 Processing batch {batch_count} ({len(emails)} emails)...")
            
            for i, email in enumerate(emails, 1):
                sender = f"{email['sender_name']} <{email['sender_email']}>" if email['sender_name'] else email['sender_email']
                
                print(f"   [{i}/{len(emails)}] {email['subject'][:50]}...", end=' ')
                
                email_dict = {
                    'subject': email['subject'],
                    'sender': sender,
                    'body_text': email['body_text'],
                    'email_date': email['email_date']
                }
                
                result = self.classify_email(email_dict)
                
                if result and result.get('email_type'):
                    email_type = result['email_type']
                    confidence = result.get('confidence', 0.5)
                    
                    print(f"✅ {email_type} ({confidence:.2f})")
                    
                    # Save to appropriate table if high confidence
                    if confidence >= 0.70 and email_type == 'subscription':
                        cursor.execute('''
                            INSERT INTO subscriptions (
                                email_account_id, source_email_id, service_name, category,
                                cost_amount, cost_frequency, status, detection_method,
                                detection_confidence
                            ) VALUES (?, ?, ?, ?, ?, ?, 'active', 'llm', ?)
                        ''', (
                            1,  # account_id
                            email['id'],
                            result.get('service_name', 'Unknown'),
                            'other',
                            result.get('cost_amount', 0.0),
                            result.get('cost_frequency', 'unknown'),
                            confidence
                        ))
                    
                    # Update email
                    cursor.execute('''
                        UPDATE raw_emails
                        SET needs_review = 0,
                            processed = 1,
                            processed_at = ?,
                            email_type = ?,
                            classification_confidence = ?,
                            classified_by = 'llm'
                        WHERE id = ?
                    ''', (datetime.now().isoformat(), email_type, confidence, email['id']))
                    
                    classified += 1
                else:
                    print(f"⚠️  Failed")
                    # Mark as skipped but remove from queue
                    cursor.execute('''
                        UPDATE raw_emails
                        SET needs_review = 0,
                            processed = 1,
                            processed_at = ?,
                            classified_by = 'llm_failed'
                        WHERE id = ?
                    ''', (datetime.now().isoformat(), email['id']))
                    skipped += 1
                
                processed += 1
                
                # Commit every 10 emails
                if processed % 10 == 0:
                    conn.commit()
            
            conn.commit()
            print(f"   ✅ Batch complete ({classified} classified, {skipped} skipped)\n")
            
            # Check if we should stop
            if max_batches and batch_count >= max_batches:
                print(f"🛑 Reached max batches limit ({max_batches})")
                break
        
        conn.close()
        
        print("=" * 70)
        print("✅ Processing Complete!")
        print("=" * 70)
        print(f"📊 Results:")
        print(f"   Total Processed: {processed}")
        print(f"   Classified: {classified}")
        print(f"   Skipped: {skipped}")
        print(f"   Batches: {batch_count}")
        print(f"\n💾 Database updated: {self.db_path}")


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Process LLM queue with Ollama')
    parser.add_argument('--batch-size', type=int, default=100, help='Emails per batch (default: 100)')
    parser.add_argument('--max-batches', type=int, default=None, help='Max batches to process (default: all)')
    parser.add_argument('--model', type=str, default=MODEL, help=f'Ollama model (default: {MODEL})')
    
    args = parser.parse_args()
    
    classifier = OllamaClassifier(model=args.model)
    classifier.process_queue(batch_size=args.batch_size, max_batches=args.max_batches)


if __name__ == '__main__':
    main()
