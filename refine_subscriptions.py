#!/usr/bin/env python3
"""
Refine auto-detected subscriptions using LLM
Improves service names, adds missing details, assigns proper icons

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
Refine auto-detected subscriptions using LLM
Improves service names, adds missing details, assigns proper icons
"""
import sqlite3
import requests
import json
from datetime import datetime

DB_PATH = '/srv/data/email_intelligence.db'
OLLAMA_URL = 'http://localhost:11434/api/generate'
MODEL = 'qwen2.5:7b-instruct-q4_K_M'

REFINEMENT_PROMPT = """You are refining subscription data for a personal finance tracking system.

Given the raw auto-detected subscription below, provide refined and accurate details. Focus on identifying the ACTUAL service provider from sender domain and email content.

Raw Subscription Data:
- Current Name: {service_name}
- Sender Email: {sender_email}
- Sender Name: {sender_name}
- Recent Subject Lines:
  {subject_examples}
- Email Body Snippets:
  {body_snippets}
- Current Category: {category}
- Cost: ${cost_amount}/{frequency}

CATEGORY OPTIONS (choose most accurate):
- streaming: Netflix, Spotify, YouTube Premium, Disney+, Hulu
- development: GitHub, GitLab, JetBrains, VS Code, npm, Docker Hub
- cloud: AWS, Azure, Google Cloud, DigitalOcean, Linode, Cloudflare
- domains: Namecheap, GoDaddy, Google Domains, Cloudflare Registrar
- productivity: Notion, Microsoft 365, Google Workspace, Slack, Zoom
- finance: Credit cards, banks, PayPal, Stripe, payment processors
- shopping: Amazon Prime, eBay, retail subscriptions
- utilities: Electric, water, internet, phone bills
- social: LinkedIn Premium, Twitter Blue, dating apps
- security: VPN services, password managers, antivirus
- communication: Email services, messaging apps, phone services
- education: Online courses, learning platforms
- other: Everything else

ICON RECOMMENDATIONS:
🎬 streaming | 💻 development | ☁️ cloud | 🌐 domains | 📊 productivity
💰 finance | 🛒 shopping | 🔧 utilities | 👥 social | 🔐 security
📧 communication | 🎓 education | 📁 other

REFINEMENT RULES:
1. READ THE EMAIL BODY SNIPPETS carefully - they contain service descriptions
2. Use SENDER DOMAIN to identify service (e.g., citicards@info15.citi.com → "Citi Credit Card")
3. Use BRAND NAMES from body content, not generic terms
4. For finance: Identify if it's a bank account, credit card, investment account, loan, etc.
5. If cost is $0 or suspicious, note it
6. Choose most specific category available
7. Look for phrases like "your [service] account", "[brand] membership", etc.

Respond with ONLY valid JSON:
{{
  "refined_name": "Proper service name with brand",
  "icon": "Best emoji icon",
  "category": "most_accurate_category",
  "notes": "Brief note if needed (max 50 chars) or empty string"
}}"""

def get_subscription_context(cursor, sub_id, source_email_id, sender_email):
    """Get context about a subscription from related emails"""
    # Get sample emails from this sender with bodies
    cursor.execute('''
        SELECT subject, body_text
        FROM raw_emails 
        WHERE sender_email = ? 
        ORDER BY email_date DESC 
        LIMIT 5
    ''', (sender_email,))
    
    emails = cursor.fetchall()
    subjects = [email[0] for email in emails]
    
    # Get body snippets (take first 500 chars of each email body)
    bodies = []
    for email in emails:
        body = email[1] or ''
        # Take first 500 chars of each email body
        if body:
            bodies.append(body[:500])
    
    return subjects, bodies

def refine_with_llm(subscription, subjects, bodies):
    """Use LLM to refine subscription details"""
    
    # Format subjects as numbered list
    subject_list = '\n  '.join([f"{i+1}. {s}" for i, s in enumerate(subjects[:3])]) if subjects else 'No subjects available'
    
    # Format body snippets as numbered list
    body_list = '\n  '.join([f"{i+1}. {b[:200]}..." for i, b in enumerate(bodies[:3])]) if bodies else 'No body content available'
    
    prompt = REFINEMENT_PROMPT.format(
        service_name=subscription['service_name'],
        sender_email=subscription['sender_email'],
        sender_name=subscription['sender_name'] or 'Unknown',
        subject_examples=subject_list,
        body_snippets=body_list,
        category=subscription['category'],
        cost_amount=subscription['cost_amount'],
        frequency=subscription['cost_frequency']
    )
    
    try:
        response = requests.post(OLLAMA_URL, json={
            'model': MODEL,
            'prompt': prompt,
            'stream': False,
            'format': 'json',  # Request JSON output
            'options': {
                'temperature': 0.2,      # Low temperature for consistency
                'top_k': 40,             # Match OpenWebUI settings
                'top_p': 0.9,
                'repeat_last_n': 64,
                'repeat_penalty': 1.1,
                'num_ctx': 8192,         # Context window
                'num_thread': 6,         # CPU threads
                'num_gpu': 256           # GPU layers
            }
        }, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            text = result.get('response', '').strip()
            
            # Extract JSON from response
            if '{' in text:
                json_start = text.index('{')
                json_end = text.rindex('}') + 1
                json_str = text[json_start:json_end]
                return json.loads(json_str)
        
        return None
        
    except Exception as e:
        print(f"  ❌ LLM error: {e}")
        return None

def refine_subscriptions(limit=None, min_confidence=None):
    """Refine auto-detected subscriptions"""
    conn = get_db_connection("email_intelligence").__enter__()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Find subscriptions needing refinement
    query = '''
        SELECT 
            s.*,
            e.sender_email,
            e.sender_name
        FROM subscriptions s
        JOIN raw_emails e ON s.source_email_id = e.id
        WHERE s.detection_method IN ('pattern', 'llm')
        AND (
            LENGTH(s.service_name) <= 3 
            OR s.icon IS NULL
            OR s.notes IS NULL
            OR s.service_name IN ('Mail', 'Emails', 'Email', 'M', 'R', 'Google', 'Youtube')
        )
    '''
    
    if min_confidence:
        query += f' AND s.detection_confidence >= {min_confidence}'
    
    query += ' ORDER BY s.cost_amount DESC'
    
    if limit:
        query += f' LIMIT {limit}'
    
    subscriptions = cursor.execute(query).fetchall()
    
    print(f"Found {len(subscriptions)} subscriptions to refine\n")
    
    refined_count = 0
    skipped_count = 0
    
    for sub in subscriptions:
        print(f"📧 {sub['service_name']} (${sub['cost_amount']}/{sub['cost_frequency']}) from {sub['sender_email']}")
        
        # Get context
        subjects, bodies = get_subscription_context(cursor, sub['id'], sub['source_email_id'], sub['sender_email'])
        
        # Refine with LLM
        refinement = refine_with_llm(dict(sub), subjects, bodies)
        
        if refinement:
            print(f"  ✨ Refined: {refinement['refined_name']} {refinement['icon']} [{refinement['category']}]")
            if refinement.get('notes'):
                print(f"     Note: {refinement['notes']}")
            
            # Update database
            cursor.execute('''
                UPDATE subscriptions
                SET 
                    service_name = ?,
                    icon = ?,
                    category = ?,
                    notes = ?,
                    updated_at = ?
                WHERE id = ?
            ''', (
                refinement['refined_name'],
                refinement['icon'],
                refinement['category'],
                refinement.get('notes', ''),
                datetime.now().isoformat(),
                sub['id']
            ))
            
            refined_count += 1
        else:
            print(f"  ⏭️  Skipped (LLM failed)")
            skipped_count += 1
        
        print()
    
    conn.commit()
    conn.close()
    
    print(f"\n✅ Refinement complete!")
    print(f"   Refined: {refined_count}")
    print(f"   Skipped: {skipped_count}")
    print(f"   Total: {len(subscriptions)}")

if __name__ == '__main__':
    import sys
    
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    min_conf = float(sys.argv[2]) if len(sys.argv) > 2 else None
    
    print(f"🔧 Subscription Refinement Tool")
    print(f"   Limit: {limit or 'None'}")
    print(f"   Min Confidence: {min_conf or 'None'}")
    print()
    
    refine_subscriptions(limit=limit, min_confidence=min_conf)
