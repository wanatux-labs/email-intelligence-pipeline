#!/usr/bin/env python3
"""
Email Classification Script
Classifies unprocessed emails using the pattern detector

REFACTORED: Using shared MCP core utilities
- Centralized database connection
- Centralized logging
- Execution context with timing
"""

import json
import sys
from datetime import datetime
from pathlib import Path

# Add base dir to path for imports
BASE_DIR = Path(__file__).parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

# Use MCP core utilities (eliminates ~20 lines of boilerplate)
from _core import (
    get_db_connection,
    get_script_logger,
    script_execution_context
)
from classifier import EnhancedEmailClassifier

# Get logger (replaces logging.basicConfig + getLogger)
logger = get_script_logger(__name__)


def classify_emails():
    """Classify all unprocessed emails"""
    
    # Use execution context (automatic timing + audit logging)
    with script_execution_context(__name__, "classify_emails") as ctx:
        
        logger.info("Starting email classification")
        classifier = EnhancedEmailClassifier()
        
        # Use db context manager (auto commit/rollback/cleanup)
        with get_db_connection("email_intelligence") as conn:
            cursor = conn.cursor()
            
            # Get unprocessed emails
            cursor.execute('''
                SELECT id, subject, sender_email, sender_name, body_text, email_date 
                FROM raw_emails 
                WHERE processed = 0
                ORDER BY email_date DESC
            ''')
            
            emails = cursor.fetchall()
            logger.info(f"Found {len(emails)} unprocessed emails")
            
            if not emails:
                logger.info("All emails already processed")
                ctx["status"] = "nothing_to_process"
                return
            
            classified_count = 0
            low_confidence_count = 0
            skipped_count = 0
            results_by_type = {}
            
            for i, email in enumerate(emails, 1):
                if i % 10 == 0:
                    logger.info(f"Processing {i}/{len(emails)}")
                
                sender = f"{email['sender_name']} <{email['sender_email']}>" if email['sender_name'] else email['sender_email']
                email_dict = {
                    'subject': email['subject'],
                    'sender': sender,
                    'body': email['body_text'] or '',
                    'date': email['email_date']
                }
                
                result = classifier.classify_email(email_dict)
                
                if result and result['email_type'] != 'other':
                    email_type = result['email_type']
                    confidence = result['confidence']
                    
                    if email_type not in results_by_type:
                        results_by_type[email_type] = []
                    
                    results_by_type[email_type].append({
                        'subject': email['subject'],
                        'sender': sender,
                        'confidence': confidence,
                        'details': result
                    })
                    
                    if confidence >= 0.70:
                        # High confidence - save to appropriate table
                        if email_type == 'subscription':
                            cursor.execute('''
                                INSERT INTO subscriptions (
                                    email_account_id, source_email_id, service_name, category,
                                    cost_amount, cost_frequency, status, detection_method,
                                    detection_confidence
                                ) VALUES (?, ?, ?, ?, ?, ?, 'active', 'pattern', ?)
                            ''', (
                                1,  # account_id
                                email['id'],
                                result['extracted_data'].get('service_name', 'Unknown'),
                                result['extracted_data'].get('category', 'other'),
                                result['extracted_data'].get('cost_amount', 0.0),
                                result['extracted_data'].get('cost_frequency', 'unknown'),
                                confidence
                            ))
                            classified_count += 1
                        
                        # Update email status
                        cursor.execute('''
                            UPDATE raw_emails 
                            SET processed = 1,
                                processed_at = ?,
                                email_type = ?,
                                classification_confidence = ?,
                                classified_by = 'pattern'
                            WHERE id = ?
                        ''', (datetime.now().isoformat(), email_type, confidence, email['id']))
                    
                    else:
                        # Low confidence - queue for LLM
                        cursor.execute('''
                            INSERT INTO email_analysis_queue (
                                raw_email_id, priority, classification_result
                            ) VALUES (?, 5, ?)
                        ''', (email['id'], json.dumps(result)))
                        
                        cursor.execute('''
                            UPDATE raw_emails 
                            SET needs_review = 1,
                                email_type = ?,
                                classification_confidence = ?
                            WHERE id = ?
                        ''', (email_type, confidence, email['id']))
                        
                        low_confidence_count += 1
                else:
                    # No detection - mark as processed
                    cursor.execute('''
                        UPDATE raw_emails 
                        SET processed = 1,
                            processed_at = ?,
                            classified_by = 'pattern'
                        WHERE id = ?
                    ''', (datetime.now().isoformat(), email['id']))
                    skipped_count += 1
            
            # Connection auto-commits here
        
        # Store results in context (for audit log)
        ctx["classified_count"] = classified_count
        ctx["low_confidence_count"] = low_confidence_count
        ctx["skipped_count"] = skipped_count
        ctx["total_processed"] = len(emails)
        ctx["results_by_type"] = {k: len(v) for k, v in results_by_type.items()}
        
        # Log summary
        logger.info(f"Classification complete: {classified_count} high confidence, "
                   f"{low_confidence_count} low confidence, {skipped_count} skipped")
        
        # Print results
        print("\n" + "=" * 70)
        print("✅ Classification Complete!")
        print("=" * 70)
        print(f"\n📊 Results:")
        print(f"   ✓ High Confidence: {classified_count}")
        print(f"   ⚠ Low Confidence (needs LLM): {low_confidence_count}")
        print(f"   ⊘ Not Financial: {skipped_count}")
        
        if results_by_type:
            print(f"\n📋 Detected by Type:")
            for email_type, items in results_by_type.items():
                print(f"\n   {email_type.upper()} ({len(items)}):")
                for item in items[:5]:  # Show first 5
                    conf_emoji = "✅" if item['confidence'] >= 0.70 else "⚠️"
                    print(f"      {conf_emoji} [{item['confidence']:.2f}] {item['subject'][:60]}")
                if len(items) > 5:
                    print(f"      ... and {len(items) - 5} more")


if __name__ == '__main__':
    classify_emails()
