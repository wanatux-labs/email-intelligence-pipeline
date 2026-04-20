#!/usr/bin/env python3
"""
Enhanced Keyword Extraction for Interactive Topic Modeling
Extracts keywords, relationships, sender patterns, and time-based trends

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
Enhanced Keyword Extraction for Interactive Topic Modeling
Extracts keywords, relationships, sender patterns, and time-based trends
"""

import os
import sys
import json
import sqlite3
from datetime import datetime
from collections import Counter, defaultdict
import re

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
DB_PATH = os.path.join(BASE_DIR, 'data', 'email_intelligence.db')

try:
    from sklearn.feature_extraction.text import TfidfVectorizer, CountVectorizer
    from sklearn.decomposition import LatentDirichletAllocation
    import numpy as np
    NLP_AVAILABLE = True
except ImportError:
    NLP_AVAILABLE = False
    print("⚠️  scikit-learn not installed")
    sys.exit(1)


class KeywordExtractor:
    """Extract keywords and relationships for interactive exploration"""
    
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        # Expanded stop words: HTML/CSS/Email entities and junk terms
        self.stop_words_custom = {
            # HTML entities
            'http', 'https', 'www', 'com', 'html', 'email', 'click', 'view',
            'unsubscribe', 'nbsp', 'ensp', 'emsp', 'amp', 'lt', 'gt', 'quot', 'rsquo',
            'mdash', 'ndash', 'hellip', 'middot', 'bull', 'trade', 'reg', 'lsquo',
            'copy', 'cent', 'pound', 'yen', 'euro', 'sup', 'sub', 'ldquo', 'rdquo',
            'zwnj', 'zwj', 'lrm', 'rlm', 'shy', 'zws',  # Zero-width entities
            
            # HTML/CSS tags and attributes
            'div', 'span', 'img', 'src', 'href', 'style', 'width', 'height',
            'border', 'cellpadding', 'cellspacing', 'align', 'valign', 'margin',
            'bgcolor', 'color', 'font', 'size', 'face', 'class', 'id', 'padding',
            'xmlns', 'meta', 'content', 'type', 'charset', 'utf', 'iso', 'ascii',
            'doctype', 'body', 'head', 'title', 'script', 'link', 'rel', 'css',
            'table', 'tr', 'td', 'th', 'thead', 'tbody', 'tfoot', 'column', 'row',
            'ul', 'ol', 'li', 'strong', 'em', 'bold', 'italic', 'underline',
            
            # Email client specific
            'mso', 'owa', 'outlook', 'gmail', 'yahoo', 'apple', 'webkit',
            
            # CSS properties
            'important', 'display', 'none', 'block', 'inline', 'flex', 'grid',
            'position', 'relative', 'absolute', 'fixed', 'top', 'bottom', 'left', 'right',
            'float', 'clear', 'overflow', 'hidden', 'visible', 'auto', 'scroll',
            
            # Common junk
            'px', 'pt', 'em', 'rem', 'vh', 'vw', 'rgb', 'rgba', 'hex',
            'jpg', 'jpeg', 'png', 'gif', 'svg', 'webp', 'pdf',
            'true', 'false', 'yes', 'no', 'null', 'undefined',
            
            # Generic terms that aren't meaningful
            'thing', 'item', 'stuff', 'something', 'anything', 'everything',
            'page', 'site', 'website', 'web', 'online', 'internet',
            'message', 'text', 'content', 'information', 'data'
        }
        
    def load_emails_with_topics(self):
        """Load emails with their LDA topic assignments"""
        conn = get_db_connection("email_intelligence").__enter__()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Load emails
        cursor.execute('''
            SELECT id, subject, sender_email, sender_name, body_text, 
                   email_date, email_type
            FROM raw_emails
            WHERE email_type = 'other'
            AND body_text IS NOT NULL
            ORDER BY email_date DESC
        ''')
        
        emails = [dict(row) for row in cursor.fetchall()]
        conn.close()
        
        print(f"✓ Loaded {len(emails)} emails")
        return emails
    
    def extract_domain(self, email):
        """Extract domain from email address"""
        if not email or '@' not in email:
            return 'unknown'
        return email.split('@')[1].lower()
    
    def clean_text(self, text):
        """Clean and normalize text"""
        if not text:
            return ""
        
        # Remove HTML tags
        text = re.sub(r'<[^>]+>', ' ', text)
        # Remove URLs
        text = re.sub(r'http[s]?://\S+', ' ', text)
        # Remove email addresses
        text = re.sub(r'\S+@\S+', ' ', text)
        # Remove special characters but keep spaces
        text = re.sub(r'[^a-zA-Z\s]', ' ', text)
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text)
        
        return text.strip().lower()
    
    def extract_tfidf_keywords(self, emails, n_keywords=20):
        """Extract top keywords using TF-IDF"""
        
        # Prepare corpus
        corpus = []
        email_metadata = []
        
        for email in emails:
            text = self.clean_text(f"{email['subject']} {email['body_text']}")
            if text:
                corpus.append(text)
                email_metadata.append({
                    'id': email['id'],
                    'sender': email['sender_email'],
                    'domain': self.extract_domain(email['sender_email']),
                    'date': email['email_date']
                })
        
        if not corpus:
            return {}
        
        print(f"✓ Processing {len(corpus)} documents...")
        
        # TF-IDF vectorization
        vectorizer = TfidfVectorizer(
            max_features=1000,
            stop_words='english',
            min_df=5,  # Must appear in at least 5 documents
            max_df=0.7,  # Must not appear in more than 70% of documents
            ngram_range=(1, 1)  # Single words only
        )
        
        tfidf_matrix = vectorizer.fit_transform(corpus)
        feature_names = vectorizer.get_feature_names_out()
        
        # Remove custom stop words and filter for quality
        valid_features = [
            (i, name) for i, name in enumerate(feature_names)
            if name not in self.stop_words_custom 
            and len(name) >= 3  # At least 3 characters
            and name.isalpha()  # Only alphabetic (no numbers/symbols)
            and not name.startswith(('http', 'www'))  # No URLs
        ]
        
        # Get top keywords globally
        feature_scores = tfidf_matrix.sum(axis=0).A1
        top_indices = feature_scores.argsort()[-n_keywords*2:][::-1]
        
        # Filter to valid, high-quality features
        valid_top = [
            (i, feature_names[i], feature_scores[i]) 
            for i in top_indices 
            if feature_names[i] not in self.stop_words_custom 
            and len(feature_names[i]) >= 3
            and feature_names[i].isalpha()
            and not feature_names[i].startswith(('http', 'www'))
        ][:n_keywords]
        
        # Build keyword data
        keyword_data = {}
        
        for idx, keyword, score in valid_top:
            # Find documents containing this keyword
            doc_indices = tfidf_matrix[:, idx].nonzero()[0]
            
            # Get senders and domains
            senders = Counter()
            domains = Counter()
            dates = []
            
            for doc_idx in doc_indices:
                meta = email_metadata[doc_idx]
                senders[meta['sender']] += 1
                domains[meta['domain']] += 1
                dates.append(meta['date'])
            
            keyword_data[keyword] = {
                'score': float(score),
                'frequency': len(doc_indices),
                'top_senders': [{'email': k, 'count': v} for k, v in senders.most_common(10)],
                'top_domains': [{'domain': k, 'count': v} for k, v in domains.most_common(10)],
                'date_range': {
                    'earliest': min(dates) if dates else None,
                    'latest': max(dates) if dates else None
                },
                'email_ids': [email_metadata[i]['id'] for i in doc_indices[:50]]  # Sample
            }
        
        print(f"✓ Extracted {len(keyword_data)} keywords")
        return keyword_data
    
    def extract_keyword_relationships(self, emails, keywords, window=50):
        """Find related keywords (co-occurrence within text windows)"""
        
        keyword_list = list(keywords.keys())
        cooccurrence = defaultdict(Counter)
        
        for email in emails:
            text = self.clean_text(f"{email['subject']} {email['body_text']}")
            words = text.split()
            
            # Find keyword positions
            keyword_positions = defaultdict(list)
            for i, word in enumerate(words):
                if word in keyword_list:
                    keyword_positions[word].append(i)
            
            # Count co-occurrences within window
            for kw1 in keyword_positions:
                for pos1 in keyword_positions[kw1]:
                    for kw2 in keyword_positions:
                        if kw1 != kw2:
                            for pos2 in keyword_positions[kw2]:
                                if abs(pos1 - pos2) <= window:
                                    cooccurrence[kw1][kw2] += 1
        
        # Convert to relationship format
        relationships = {}
        for kw, related in cooccurrence.items():
            relationships[kw] = [
                {'keyword': k, 'strength': v} 
                for k, v in related.most_common(10)
            ]
        
        print(f"✓ Extracted relationships for {len(relationships)} keywords")
        return relationships
    
    def extract_time_trends(self, emails, keywords):
        """Extract keyword trends over time (monthly)"""
        
        keyword_list = list(keywords.keys())
        monthly_counts = defaultdict(lambda: Counter())
        
        for email in emails:
            text = self.clean_text(f"{email['subject']} {email['body_text']}")
            
            # Extract month
            try:
                date_obj = datetime.fromisoformat(email['email_date'].replace('Z', '+00:00'))
                month_key = date_obj.strftime('%Y-%m')
            except:
                continue
            
            # Count keywords
            words = set(text.split())
            for keyword in keyword_list:
                if keyword in words:
                    monthly_counts[month_key][keyword] += 1
        
        # Convert to time series format
        trends = defaultdict(list)
        months = sorted(monthly_counts.keys())
        
        for keyword in keyword_list:
            for month in months:
                trends[keyword].append({
                    'month': month,
                    'count': monthly_counts[month][keyword]
                })
        
        print(f"✓ Extracted trends across {len(months)} months")
        return dict(trends)
    
    def save_to_database(self, keywords, relationships, trends):
        """Save keyword data to database"""
        
        conn = get_db_connection("email_intelligence").__enter__()
        cursor = conn.cursor()
        
        # Create keywords table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS email_keywords (
                keyword TEXT PRIMARY KEY,
                score REAL,
                frequency INTEGER,
                top_senders TEXT,
                top_domains TEXT,
                date_range TEXT,
                related_keywords TEXT,
                time_trend TEXT,
                sample_email_ids TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Insert keywords
        for keyword, data in keywords.items():
            cursor.execute('''
                INSERT OR REPLACE INTO email_keywords 
                (keyword, score, frequency, top_senders, top_domains, 
                 date_range, related_keywords, time_trend, sample_email_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                keyword,
                data['score'],
                data['frequency'],
                json.dumps(data['top_senders']),
                json.dumps(data['top_domains']),
                json.dumps(data['date_range']),
                json.dumps(relationships.get(keyword, [])),
                json.dumps(trends.get(keyword, [])),
                json.dumps(data['email_ids'])
            ))
        
        conn.commit()
        conn.close()
        
        print(f"✅ Saved {len(keywords)} keywords to database")


def main():
    """Main execution"""
    
    if not NLP_AVAILABLE:
        print("❌ scikit-learn required")
        return 1
    
    print("=" * 60)
    print("KEYWORD EXTRACTION FOR INTERACTIVE TOPIC MODELING")
    print("=" * 60)
    
    extractor = KeywordExtractor()
    
    # Load emails
    print("\n📧 Loading emails...")
    emails = extractor.load_emails_with_topics()
    
    if not emails:
        return 1
    
    # Extract keywords
    print("\n🔑 Extracting keywords with TF-IDF...")
    keywords = extractor.extract_tfidf_keywords(emails, n_keywords=50)
    
    # Extract relationships
    print("\n🔗 Finding keyword relationships...")
    relationships = extractor.extract_keyword_relationships(emails, keywords)
    
    # Extract time trends
    print("\n📊 Analyzing time trends...")
    trends = extractor.extract_time_trends(emails, keywords)
    
    # Save to database
    print("\n💾 Saving to database...")
    extractor.save_to_database(keywords, relationships, trends)
    
    print("\n" + "=" * 60)
    print("✅ KEYWORD EXTRACTION COMPLETE")
    print("=" * 60)
    print(f"\nTop 10 Keywords:")
    for i, (keyword, data) in enumerate(list(keywords.items())[:10], 1):
        top_domain = data['top_domains'][0]['domain'] if data['top_domains'] else 'N/A'
        print(f"{i:2d}. {keyword:20s} ({data['frequency']:4d} emails, {top_domain})")
    
    return 0


if __name__ == '__main__':
    sys.exit(main())
