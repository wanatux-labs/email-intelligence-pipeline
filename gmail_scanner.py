#!/usr/bin/env python3
"""
Gmail API Integration Helper
Fetches emails from Gmail and saves to email_intelligence database

Prerequisites:
1. Install: pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
2. Enable Gmail API in Google Cloud Console
3. Download credentials.json from Google Cloud Console
4. Place credentials.json in /srv/config/

Usage:
    python gmail_scanner.py --max-emails 1000 --days 730 --analyze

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
Gmail API Integration Helper
Fetches emails from Gmail and saves to email_intelligence database

Prerequisites:
1. Install: pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
2. Enable Gmail API in Google Cloud Console
3. Download credentials.json from Google Cloud Console
4. Place credentials.json in /srv/config/

Usage:
    python gmail_scanner.py --max-emails 1000 --days 730 --analyze
"""

import os
import sys
import json
import base64
import sqlite3
import argparse
from datetime import datetime, timedelta
from typing import List, Dict

# Gmail API imports (install: pip install google-auth google-auth-oauthlib google-api-python-client)
try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    GMAIL_API_AVAILABLE = True
except ImportError:
    GMAIL_API_AVAILABLE = False
    print("⚠️  Gmail API libraries not installed")
    print("Install with: pip install google-auth google-auth-oauthlib google-api-python-client")

# If modifying these scopes, delete the file token.json.
SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']

# Paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
CREDENTIALS_PATH = os.path.join(BASE_DIR, 'config', 'oauth_client.json')
TOKEN_PATH = os.path.join(BASE_DIR, 'config', 'oauth_token.json')
DB_PATH = os.path.join(BASE_DIR, 'data', 'email_intelligence.db')


class GmailScanner:
    """Scans Gmail for subscription-related emails and saves to database"""
    
    def __init__(self, credentials_path=CREDENTIALS_PATH, token_path=TOKEN_PATH, db_path=DB_PATH):
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.db_path = db_path
        self.service = None
        self.account_id = None
    
    def authenticate(self):
        """Authenticate with Gmail API"""
        if not GMAIL_API_AVAILABLE:
            raise Exception("Gmail API libraries not installed")
        
        creds = None
        
        # Token file stores the user's access and refresh tokens
        if os.path.exists(self.token_path):
            creds = Credentials.from_authorized_user_file(self.token_path, SCOPES)
        
        # If no valid credentials, let user log in
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not os.path.exists(self.credentials_path):
                    raise FileNotFoundError(
                        f"Credentials file not found: {self.credentials_path}\n"
                        "Download from Google Cloud Console and save as oauth_client.json"
                    )
                
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_path, SCOPES
                )
                creds = flow.run_local_server(port=0)
            
            # Save the credentials for next run
            with open(self.token_path, 'w') as token:
                token.write(creds.to_json())
        
        self.service = build('gmail', 'v1', credentials=creds)
        return True
    
    def search_emails(self, query: str, max_results: int = None) -> List[Dict]:
        """
        Search emails with Gmail query syntax (with pagination)
        Gets ALL matching emails if max_results is None
        
        Common queries:
        - 'subscription OR renewal OR receipt'
        - 'from:netflix.com OR from:spotify.com'
        - 'after:2024/01/01'
        """
        try:
            all_messages = []
            page_token = None
            
            while True:
                # Request 500 per page (Gmail API max)
                results = self.service.users().messages().list(
                    userId='me',
                    q=query,
                    maxResults=500,
                    pageToken=page_token
                ).execute()
                
                messages = results.get('messages', [])
                all_messages.extend(messages)
                
                print(f"   Fetched {len(all_messages)} message IDs so far...", end='\r')
                
                # Check if there are more pages
                page_token = results.get('nextPageToken')
                if not page_token or len(messages) == 0:
                    break
                
                # Stop if we hit max_results limit
                if max_results and len(all_messages) >= max_results:
                    all_messages = all_messages[:max_results]
                    break
            
            print(f"   Fetched {len(all_messages)} message IDs total       ")
            return all_messages
        
        except HttpError as error:
            print(f'An error occurred: {error}')
            return []
    
    def get_email_details(self, message_id: str) -> Dict:
        """Fetch full email details"""
        try:
            message = self.service.users().messages().get(
                userId='me',
                id=message_id,
                format='full'
            ).execute()
            
            # Extract headers
            headers = message['payload']['headers']
            subject = next((h['value'] for h in headers if h['name'].lower() == 'subject'), '')
            sender = next((h['value'] for h in headers if h['name'].lower() == 'from'), '')
            date_str = next((h['value'] for h in headers if h['name'].lower() == 'date'), '')
            
            # Parse date
            try:
                from email.utils import parsedate_to_datetime
                email_date = parsedate_to_datetime(date_str)
            except:
                email_date = datetime.now()
            
            # Extract body
            body = self._extract_body(message['payload'])
            
            return {
                'id': message_id,
                'subject': subject,
                'sender': sender,
                'date': email_date.isoformat(),
                'body': body
            }
        
        except HttpError as error:
            print(f'Error fetching email {message_id}: {error}')
            return None
    
    def _extract_body(self, payload) -> str:
        """Extract email body from payload"""
        body = ""
        
        if 'parts' in payload:
            for part in payload['parts']:
                if part['mimeType'] == 'text/plain':
                    if 'data' in part['body']:
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
                        break
                elif part['mimeType'] == 'text/html' and not body:
                    if 'data' in part['body']:
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8')
        else:
            if 'body' in payload and 'data' in payload['body']:
                body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8')
        
        return body
    
    def get_account_id(self, email_address: str) -> int:
        """Get or verify account ID from database"""
        conn = get_db_connection("email_intelligence").__enter__()
        cursor = conn.cursor()
        
        cursor.execute('SELECT id FROM email_accounts WHERE email_address = ?', (email_address,))
        result = cursor.fetchone()
        
        conn.close()
        
        if not result:
            raise ValueError(f"Email account '{email_address}' not found in database. Add it first with: "
                           f"sqlite3 {self.db_path} \"INSERT INTO email_accounts (email_address, display_name, account_type) "
                           f"VALUES ('{email_address}', 'Your Name', 'gmail');\"")
        
        return result[0]
    
    def save_raw_email(self, email_data: Dict, account_id: int) -> int:
        """Save raw email to database and return row ID"""
        conn = get_db_connection("email_intelligence").__enter__()
        cursor = conn.cursor()
        
        # Check if already exists
        cursor.execute('SELECT id FROM raw_emails WHERE gmail_message_id = ?', (email_data['id'],))
        existing = cursor.fetchone()
        
        if existing:
            conn.close()
            return existing[0]  # Return existing ID
        
        # Extract sender name and email
        sender = email_data['sender']
        sender_email = sender.split('<')[-1].strip('>') if '<' in sender else sender
        sender_name = sender.split('<')[0].strip() if '<' in sender else ''
        
        cursor.execute('''
            INSERT INTO raw_emails (
                email_account_id, gmail_message_id, subject, sender_email, sender_name,
                email_date, body_text, processed
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0)
        ''', (
            account_id,
            email_data['id'],
            email_data['subject'],
            sender_email,
            sender_name,
            email_data['date'],
            email_data['body']
        ))
        
        email_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        return email_id
    
    def scan_for_subscriptions(self, days_back: int = 365, max_emails: int = 100, email_address: str = None) -> List[Dict]:
        """
        Scan Gmail for subscription-related emails and save to database
        """
        # Get account ID
        if email_address:
            self.account_id = self.get_account_id(email_address)
        elif not self.account_id:
            raise ValueError("Email address must be provided or set via get_account_id()")
        
        # Build query
        date_filter = datetime.now() - timedelta(days=days_back)
        date_str = date_filter.strftime('%Y/%m/%d')
        
        query = f'''
            (subscription OR renewal OR receipt OR invoice OR billing OR "payment confirmation" OR purchase OR order)
            after:{date_str}
        '''
        
        print(f"🔍 Searching for emails (account ID: {self.account_id})...")
        print(f"   Query: {query.strip()}")
        
        message_list = self.search_emails(query, max_emails)
        
        print(f"📧 Found {len(message_list)} potential emails")
        
        emails_saved = 0
        emails_skipped = 0
        for i, msg in enumerate(message_list, 1):
            print(f"   Processing email {i}/{len(message_list)} (saved: {emails_saved}, skipped: {emails_skipped})...", end='\r')
            email_data = self.get_email_details(msg['id'])
            if email_data:
                email_id = self.save_raw_email(email_data, self.account_id)
                if email_id:
                    # Check if this was a new insert or existing
                    conn = get_db_connection("email_intelligence").__enter__()
                    cursor = conn.cursor()
                    cursor.execute('SELECT processed FROM raw_emails WHERE id = ?', (email_id,))
                    result = cursor.fetchone()
                    conn.close()
                    
                    if result and result[0] == 0:
                        emails_saved += 1
                    else:
                        emails_skipped += 1
        
        print(f"\n✅ Saved {emails_saved} new emails, skipped {emails_skipped} duplicates")
        
        # Update account last_scan timestamp
        conn = get_db_connection("email_intelligence").__enter__()
        cursor = conn.cursor()
        cursor.execute('UPDATE email_accounts SET last_scanned_at = ?, total_emails_scanned = total_emails_scanned + ? WHERE id = ?', 
                      (datetime.now().isoformat(), emails_saved, self.account_id))
        conn.commit()
        conn.close()
        
        return emails_saved


def main():
    parser = argparse.ArgumentParser(description='Scan Gmail for subscriptions and save to database')
    parser.add_argument('--days', type=int, default=365, help='Days back to scan (default: 365)')
    parser.add_argument('--max-emails', type=int, default=None, help='Max emails to fetch (default: ALL emails)')
    parser.add_argument('--email', type=str, help='Gmail account email address (must exist in database)')
    parser.add_argument('--analyze', action='store_true', help='Also classify emails using pattern detector')
    
    args = parser.parse_args()
    
    if not GMAIL_API_AVAILABLE:
        print("\n❌ Gmail API libraries not installed")
        print("\nInstall with:")
        print("   pip install google-auth google-auth-oauthlib google-api-python-client")
        sys.exit(1)
    
    # Get email address from database if not provided
    if not args.email:
        conn = get_db_connection("email_intelligence").__enter__()
        cursor = conn.cursor()
        cursor.execute('SELECT email_address FROM email_accounts LIMIT 1')
        result = cursor.fetchone()
        conn.close()
        
        if not result:
            print("\n❌ No email accounts found in database")
            print("\nAdd an account first:")
            print(f'   sqlite3 {DB_PATH} "INSERT INTO email_accounts (email_address, display_name, account_type) '
                  'VALUES (\'your@gmail.com\', \'Your Name\', \'gmail\');"')
            sys.exit(1)
        
        args.email = result[0]
    
    print("=" * 70)
    print("📧 Gmail Email Intelligence Scanner")
    print("=" * 70)
    print(f"Account: {args.email}")
    print(f"Database: {DB_PATH}")
    
    scanner = GmailScanner()
    
    try:
        print("\n🔐 Authenticating with Gmail...")
        scanner.authenticate()
        print("✅ Authentication successful")
        
        print(f"\n📥 Scanning last {args.days} days for emails...")
        emails_saved = scanner.scan_for_subscriptions(
            days_back=args.days, 
            max_emails=args.max_emails,
            email_address=args.email
        )
        
        print(f"\n💾 Saved {emails_saved} new emails to database")
        
        # Optionally analyze
        if args.analyze:
            print("\n🔍 Classifying emails with pattern detector...")
            sys.path.insert(0, BASE_DIR)
            from classifier import EnhancedEmailClassifier
            
            classifier = EnhancedEmailClassifier()
            
            # Get unclassified emails
            conn = get_db_connection("email_intelligence").__enter__()
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id, subject, sender_email, sender_name, body_text, email_date 
                FROM raw_emails 
                WHERE processed = 0
                ORDER BY email_date DESC
            ''')
            
            emails = cursor.fetchall()
            print(f"   Found {len(emails)} emails to classify")
            
            classified_count = 0
            low_confidence_count = 0
            
            for email in emails:
                sender = f"{email['sender_name']} <{email['sender_email']}>" if email['sender_name'] else email['sender_email']
                email_dict = {
                    'subject': email['subject'],
                    'sender': sender,
                    'body': email['body_text'] or '',
                    'date': email['email_date']
                }
                
                result = classifier.classify_email(email_dict)
                
                if result and result['detected']:
                    email_type = result['type']
                    confidence = result['confidence']
                    
                    if confidence >= 0.70:
                        # High confidence - save to appropriate table
                        if email_type == 'subscription':
                            cursor.execute('''
                                INSERT INTO subscriptions (
                                    account_id, source_email_id, service_name, category,
                                    cost_amount, cost_frequency, status, detection_method,
                                    detection_confidence
                                ) VALUES (?, ?, ?, ?, ?, ?, 'active', 'pattern', ?)
                            ''', (
                                scanner.account_id, email['id'],
                                result.get('service_name', 'Unknown'),
                                result.get('category', 'other'),
                                result.get('cost_amount', 0.0),
                                result.get('cost_frequency', 'unknown'),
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
                                email_id, priority, suggested_type, pattern_confidence, pattern_metadata
                            ) VALUES (?, 'normal', ?, ?, ?)
                        ''', (email['id'], email_type, confidence, json.dumps(result)))
                        
                        cursor.execute('''
                            UPDATE raw_emails 
                            SET needs_review = 1,
                                email_type = ?,
                                classification_confidence = ?
                            WHERE id = ?
                        ''', (email_type, confidence, email['id']))
                        
                        low_confidence_count += 1
            
            conn.commit()
            conn.close()
            
            print(f"✅ Classified {classified_count} emails with high confidence")
            print(f"📋 Queued {low_confidence_count} emails for LLM analysis")
        
        print("\n" + "=" * 70)
        print("✅ Scan complete!")
        print("=" * 70)
        print(f"\nNext steps:")
        if args.analyze:
            print(f"1. Review classified emails in database: {DB_PATH}")
            print(f"2. Process LLM queue with Ollama integration (coming soon)")
            print(f"3. View results in dashboard")
        else:
            print(f"1. Run with --analyze to classify emails")
            print(f"2. View raw emails in database: {DB_PATH}")
        
    except FileNotFoundError as e:
        print(f"\n❌ Error: {e}")
        print("\nSetup instructions:")
        print("1. Go to: https://console.cloud.google.com/")
        print("2. Enable Gmail API for your project")
        print("3. Create OAuth 2.0 credentials (Desktop app)")
        print("4. Download credentials as JSON")
        print(f"5. Save to: {CREDENTIALS_PATH}")
    
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()
