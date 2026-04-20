#!/usr/bin/env python3
"""
Extract ALL Email Types to Their Tables
Populates transactions, invoices, purchases, and registrations tables
from already-classified emails in raw_emails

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
Extract ALL Email Types to Their Tables
Populates transactions, invoices, purchases, and registrations tables
from already-classified emails in raw_emails
"""

import os
import sys
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
DB_PATH = os.path.join(BASE_DIR, 'data', 'email_intelligence.db')

# Add parent dir to path
sys.path.insert(0, BASE_DIR)
from classifier import EnhancedEmailClassifier


def extract_all_types():
    """Extract payments, invoices, purchases, and enrollments to their tables"""
    
    print("=" * 70)
    print("📊 Email Intelligence - Extract All Types")
    print("=" * 70)
    print(f"Database: {DB_PATH}\n")
    
    classifier = EnhancedEmailClassifier()
    
    conn = get_db_connection("email_intelligence").__enter__()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Get counts
    cursor.execute("SELECT email_type, COUNT(*) as count FROM raw_emails WHERE email_type IS NOT NULL AND email_type != '' AND email_type != 'other' GROUP BY email_type")
    type_counts = {row['email_type']: row['count'] for row in cursor.fetchall()}
    
    print("📧 Classified Emails:")
    for email_type, count in sorted(type_counts.items()):
        print(f"   {email_type}: {count}")
    
    print("\n" + "=" * 70)
    print("Starting extraction...\n")
    
    stats = {
        'payment': 0,
        'invoice': 0,
        'purchase': 0,
        'enrollment': 0,
        'subscription': 0
    }
    
    # Process each type
    for email_type in ['payment', 'invoice', 'purchase', 'enrollment']:
        print(f"\n🔍 Processing {email_type.upper()}s...")
        
        # Get emails of this type that aren't yet extracted
        if email_type == 'payment':
            # Check which payments aren't in transactions yet
            cursor.execute('''
                SELECT r.id, r.subject, r.sender_email, r.sender_name, r.body_text, r.email_date
                FROM raw_emails r
                WHERE r.email_type = 'payment'
                AND NOT EXISTS (
                    SELECT 1 FROM transactions t WHERE t.source_email_id = r.id
                )
            ''')
        elif email_type == 'invoice':
            cursor.execute('''
                SELECT r.id, r.subject, r.sender_email, r.sender_name, r.body_text, r.email_date
                FROM raw_emails r
                WHERE r.email_type = 'invoice'
                AND NOT EXISTS (
                    SELECT 1 FROM invoices i WHERE i.source_email_id = r.id
                )
            ''')
        elif email_type == 'purchase':
            cursor.execute('''
                SELECT r.id, r.subject, r.sender_email, r.sender_name, r.body_text, r.email_date
                FROM raw_emails r
                WHERE r.email_type = 'purchase'
                AND NOT EXISTS (
                    SELECT 1 FROM purchases p WHERE p.source_email_id = r.id
                )
            ''')
        elif email_type == 'enrollment':
            cursor.execute('''
                SELECT r.id, r.subject, r.sender_email, r.sender_name, r.body_text, r.email_date
                FROM raw_emails r
                WHERE r.email_type = 'enrollment'
                AND NOT EXISTS (
                    SELECT 1 FROM registrations reg WHERE reg.source_email_id = r.id
                )
            ''')
        
        emails = cursor.fetchall()
        print(f"   Found {len(emails)} {email_type}s to extract")
        
        if not emails:
            continue
        
        for i, email in enumerate(emails, 1):
            if i % 50 == 0:
                print(f"   Progress: {i}/{len(emails)}...")
            
            sender = f"{email['sender_name']} <{email['sender_email']}>" if email['sender_name'] else email['sender_email']
            
            email_dict = {
                'subject': email['subject'],
                'sender': sender,
                'body': email['body_text'] or '',
                'date': email['email_date']
            }
            
            # Use classifier to extract data
            result = classifier.classify_email(email_dict)
            extracted = result.get('extracted_data', {})
            
            try:
                if email_type == 'payment':
                    cursor.execute('''
                        INSERT INTO transactions (
                            email_account_id, source_email_id, transaction_date,
                            amount, currency, recipient, payment_method,
                            category, description, detection_method, detection_confidence
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pattern', 0.70)
                    ''', (
                        1,  # account_id
                        email['id'],
                        extracted.get('transaction_date') or email['email_date'],
                        extracted.get('amount', 0.0),
                        'USD',
                        extracted.get('recipient', 'Unknown'),
                        extracted.get('payment_method', ''),
                        extracted.get('category', 'other'),
                        extracted.get('description') or email['subject']
                    ))
                    stats['payment'] += 1
                
                elif email_type == 'invoice':
                    cursor.execute('''
                        INSERT INTO invoices (
                            email_account_id, source_email_id, invoice_date,
                            due_date, biller_name, amount_due, currency,
                            invoice_number, payment_status, category,
                            detection_method, detection_confidence
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'unpaid', ?, 'pattern', 0.70)
                    ''', (
                        1,  # account_id
                        email['id'],
                        email['email_date'],
                        extracted.get('due_date') or email['email_date'],
                        extracted.get('biller_name', 'Unknown'),
                        extracted.get('amount_due', 0.0),
                        'USD',
                        extracted.get('invoice_number', ''),
                        extracted.get('category', 'other')
                    ))
                    stats['invoice'] += 1
                
                elif email_type == 'purchase':
                    cursor.execute('''
                        INSERT INTO purchases (
                            email_account_id, source_email_id, purchase_date,
                            store_name, order_id, total_amount, currency,
                            shipping_status, tracking_number, category,
                            detection_method, detection_confidence
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pattern', 0.70)
                    ''', (
                        1,  # account_id
                        email['id'],
                        email['email_date'],
                        extracted.get('store_name', 'Unknown'),
                        extracted.get('order_id', ''),
                        extracted.get('total_amount', 0.0),
                        'USD',
                        extracted.get('shipping_status', 'ordered'),
                        extracted.get('tracking_number', ''),
                        extracted.get('category', 'other')
                    ))
                    stats['purchase'] += 1
                
                elif email_type == 'enrollment':
                    cursor.execute('''
                        INSERT INTO registrations (
                            email_account_id, source_email_id, registration_date,
                            service_name, service_domain, registered_email,
                            account_type, account_status, category,
                            detection_method, detection_confidence
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, 'pattern', 0.70)
                    ''', (
                        1,  # account_id
                        email['id'],
                        email['email_date'],
                        extracted.get('service_name', 'Unknown'),
                        extracted.get('service_domain', ''),
                        email['sender_email'],  # Fixed: direct access instead of .get()
                        extracted.get('account_type', 'free'),
                        extracted.get('category', 'other')
                    ))
                    stats['enrollment'] += 1
                
            except sqlite3.IntegrityError as e:
                print(f"   ⚠️  Skipping duplicate: {email['subject'][:50]}")
                continue
            except Exception as e:
                print(f"   ❌ Error processing {email['subject'][:50]}: {e}")
                continue
        
        conn.commit()
        print(f"   ✅ Extracted {stats[email_type]} {email_type}s")
    
    conn.close()
    
    print("\n" + "=" * 70)
    print("✅ Extraction Complete!")
    print("=" * 70)
    print(f"\n📊 Results:")
    print(f"   💰 Payments: {stats['payment']} → transactions table")
    print(f"   📄 Invoices: {stats['invoice']} → invoices table")
    print(f"   📦 Purchases: {stats['purchase']} → purchases table")
    print(f"   📧 Enrollments: {stats['enrollment']} → registrations table")
    
    # Show table counts
    conn = get_db_connection("email_intelligence").__enter__()
    cursor = conn.cursor()
    
    print(f"\n📊 Current Table Counts:")
    for table in ['transactions', 'invoices', 'purchases', 'registrations', 'subscriptions']:
        cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
        count = cursor.fetchone()[0]
        print(f"   {table}: {count}")
    
    conn.close()
    
    print(f"\n💾 Database: {DB_PATH}")


if __name__ == '__main__':
    extract_all_types()
