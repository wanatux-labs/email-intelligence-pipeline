#!/usr/bin/env python3
"""
Topic Modeling & Trend Analysis for "Other" Emails
Uses LDA and NMF to discover topics in non-financial emails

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
Topic Modeling & Trend Analysis for "Other" Emails
Uses LDA and NMF to discover topics in non-financial emails
"""

import os
import sys
import json
import sqlite3
from datetime import datetime
from collections import Counter
import re

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
DB_PATH = os.path.join(BASE_DIR, 'data', 'email_intelligence.db')

try:
    from sklearn.feature_extraction.text import TfidfVectorizer, CountVectorizer
    from sklearn.decomposition import LatentDirichletAllocation, NMF
    from sklearn.preprocessing import normalize
    import numpy as np
    NLP_AVAILABLE = True
except ImportError:
    NLP_AVAILABLE = False
    print("⚠️  scikit-learn not installed")
    print("Install with: pip install scikit-learn numpy")


class EmailTopicAnalyzer:
    """Analyze topics in non-financial emails"""
    
    def __init__(self, db_path=DB_PATH, n_topics=10):
        self.db_path = db_path
        self.n_topics = n_topics
        self.topics = []
        self.trends = {}
        
    def load_other_emails(self):
        """Load 'other' category emails"""
        conn = get_db_connection("email_intelligence").__enter__()
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT id, subject, sender_email, sender_name, body_text, email_date
            FROM raw_emails
            WHERE email_type = 'other'
            ORDER BY email_date DESC
        ''')
        
        emails = cursor.fetchall()
        conn.close()
        
        print(f"📧 Loaded {len(emails)} 'other' emails for analysis\n")
        return emails
    
    def preprocess_text(self, text):
        """Clean and preprocess email text"""
        if not text:
            return ""
        
        # Convert to lowercase
        text = text.lower()
        
        # Remove URLs
        text = re.sub(r'http\S+|www.\S+', '', text)
        
        # Remove email addresses
        text = re.sub(r'\S+@\S+', '', text)
        
        # Remove special characters but keep spaces
        text = re.sub(r'[^a-zA-Z\s]', ' ', text)
        
        # Remove extra whitespace
        text = ' '.join(text.split())
        
        return text
    
    def extract_topics_lda(self, emails, n_topics=10, n_words=10):
        """Extract topics using Latent Dirichlet Allocation"""
        print(f"🔍 Running LDA topic modeling ({n_topics} topics)...")
        
        # Combine subject and body (first 500 chars)
        documents = []
        for email in emails:
            subject = self.preprocess_text(email['subject'])
            body = self.preprocess_text((email['body_text'] or '')[:500])
            doc = f"{subject} {body}"
            documents.append(doc)
        
        # Create document-term matrix
        vectorizer = CountVectorizer(
            max_features=1000,
            min_df=5,
            max_df=0.7,
            stop_words='english',
            ngram_range=(1, 2)
        )
        
        doc_term_matrix = vectorizer.fit_transform(documents)
        
        # Run LDA
        lda = LatentDirichletAllocation(
            n_components=n_topics,
            random_state=42,
            max_iter=20,
            learning_method='online'
        )
        
        lda.fit(doc_term_matrix)
        
        # Extract topics
        feature_names = vectorizer.get_feature_names_out()
        topics = []
        
        for topic_idx, topic in enumerate(lda.components_):
            top_words_idx = topic.argsort()[-n_words:][::-1]
            top_words = [feature_names[i] for i in top_words_idx]
            topics.append({
                'id': topic_idx + 1,
                'method': 'LDA',
                'keywords': top_words,
                'name': self._infer_topic_name(top_words)
            })
        
        # Assign topics to emails
        doc_topics = lda.transform(doc_term_matrix)
        
        return topics, doc_topics, documents
    
    def extract_topics_nmf(self, emails, n_topics=10, n_words=10):
        """Extract topics using Non-negative Matrix Factorization"""
        print(f"🔍 Running NMF topic modeling ({n_topics} topics)...")
        
        # Combine subject and body
        documents = []
        for email in emails:
            subject = self.preprocess_text(email['subject'])
            body = self.preprocess_text((email['body_text'] or '')[:500])
            doc = f"{subject} {body}"
            documents.append(doc)
        
        # Create TF-IDF matrix
        vectorizer = TfidfVectorizer(
            max_features=1000,
            min_df=5,
            max_df=0.7,
            stop_words='english',
            ngram_range=(1, 2)
        )
        
        tfidf_matrix = vectorizer.fit_transform(documents)
        
        # Run NMF
        nmf = NMF(
            n_components=n_topics,
            random_state=42,
            max_iter=200,
            init='nndsvda'
        )
        
        nmf.fit(tfidf_matrix)
        
        # Extract topics
        feature_names = vectorizer.get_feature_names_out()
        topics = []
        
        for topic_idx, topic in enumerate(nmf.components_):
            top_words_idx = topic.argsort()[-n_words:][::-1]
            top_words = [feature_names[i] for i in top_words_idx]
            topics.append({
                'id': topic_idx + 1,
                'method': 'NMF',
                'keywords': top_words,
                'name': self._infer_topic_name(top_words)
            })
        
        # Assign topics to emails
        doc_topics = nmf.transform(tfidf_matrix)
        
        return topics, doc_topics, documents
    
    def _infer_topic_name(self, keywords):
        """Infer a human-readable name from topic keywords"""
        # Common topic patterns
        patterns = {
            'news': ['news', 'article', 'story', 'report', 'breaking', 'updates', 'newsletter', 'latest'],
            'notifications': ['notification', 'alert', 'reminder', 'update', 'new', 'activity'],
            'social': ['friend', 'comment', 'like', 'share', 'post', 'tagged', 'mentioned'],
            'marketing': ['sale', 'offer', 'discount', 'deal', 'save', 'promo', 'limited', 'exclusive'],
            'events': ['event', 'meeting', 'conference', 'webinar', 'register', 'rsvp', 'join'],
            'security': ['security', 'password', 'login', 'verify', 'authentication', 'suspicious', 'alert'],
            'shipping': ['shipped', 'delivery', 'tracking', 'package', 'carrier', 'arriving'],
            'community': ['community', 'forum', 'discussion', 'thread', 'reply', 'question'],
            'jobs': ['job', 'career', 'hiring', 'position', 'apply', 'opportunity', 'candidate'],
            'health': ['health', 'medical', 'appointment', 'doctor', 'patient', 'care'],
            'travel': ['flight', 'hotel', 'booking', 'reservation', 'trip', 'travel'],
            'local': ['city', 'local', 'area', 'neighborhood', 'community', 'town']
        }
        
        keywords_str = ' '.join(keywords[:5]).lower()
        
        for topic_name, topic_keywords in patterns.items():
            if any(kw in keywords_str for kw in topic_keywords):
                return topic_name.capitalize()
        
        # Default: use most prominent word
        return keywords[0].replace('_', ' ').title()
    
    def analyze_trends(self, emails, doc_topics):
        """Analyze topic trends over time"""
        print("📈 Analyzing trends over time...")
        
        # Group by month
        monthly_topics = {}
        
        for i, email in enumerate(emails):
            date = datetime.fromisoformat(email['email_date'])
            month_key = date.strftime('%Y-%m')
            
            if month_key not in monthly_topics:
                monthly_topics[month_key] = []
            
            # Get dominant topic for this email
            dominant_topic = doc_topics[i].argmax()
            monthly_topics[month_key].append(dominant_topic)
        
        # Calculate topic distribution per month
        trends = {}
        for month, topics_list in sorted(monthly_topics.items()):
            topic_counts = Counter(topics_list)
            trends[month] = {
                'total_emails': len(topics_list),
                'topic_distribution': dict(topic_counts)
            }
        
        return trends
    
    def analyze_senders(self, emails, doc_topics, top_n=20):
        """Analyze top senders and their topics"""
        print("📬 Analyzing top senders...")
        
        sender_topics = {}
        
        for i, email in enumerate(emails):
            sender = email['sender_email']
            
            if sender not in sender_topics:
                sender_topics[sender] = {
                    'count': 0,
                    'topics': [],
                    'sender_name': email['sender_name']
                }
            
            sender_topics[sender]['count'] += 1
            dominant_topic = doc_topics[i].argmax()
            sender_topics[sender]['topics'].append(dominant_topic)
        
        # Get top senders
        top_senders = sorted(
            sender_topics.items(),
            key=lambda x: x[1]['count'],
            reverse=True
        )[:top_n]
        
        # Calculate dominant topic for each sender
        result = []
        for sender_email, data in top_senders:
            topic_counts = Counter(data['topics'])
            dominant_topic = topic_counts.most_common(1)[0][0]
            
            result.append({
                'sender_email': sender_email,
                'sender_name': data['sender_name'],
                'email_count': data['count'],
                'dominant_topic_id': int(dominant_topic),
                'topic_distribution': dict(topic_counts)
            })
        
        return result
    
    def save_results(self, topics, trends, top_senders):
        """Save analysis results to database"""
        print("\n💾 Saving results to database...")
        
        conn = get_db_connection("email_intelligence").__enter__()
        cursor = conn.cursor()
        
        # Clear existing data
        cursor.execute('DELETE FROM email_topics')
        cursor.execute('DELETE FROM email_trends')
        
        # Save topics
        for topic in topics:
            cursor.execute('''
                INSERT INTO email_topics (topic_id, topic_name, keywords, method)
                VALUES (?, ?, ?, ?)
            ''', (
                topic['id'],
                topic['name'],
                json.dumps(topic['keywords']),
                topic['method']
            ))
        
        # Save trends
        for month, data in trends.items():
            cursor.execute('''
                INSERT INTO email_trends (month, total_emails, topic_distribution)
                VALUES (?, ?, ?)
            ''', (
                month,
                data['total_emails'],
                json.dumps(data['topic_distribution'])
            ))
        
        conn.commit()
        conn.close()
        
        print("✅ Results saved!")
    
    def run_analysis(self, use_nmf=False):
        """Run complete topic analysis"""
        if not NLP_AVAILABLE:
            print("❌ scikit-learn is required for topic modeling")
            print("Install with: pip install scikit-learn numpy")
            return
        
        print("=" * 70)
        print("🧠 Email Topic Modeling & Trend Analysis")
        print("=" * 70)
        print(f"Database: {self.db_path}")
        print(f"Method: {'NMF' if use_nmf else 'LDA'}")
        print(f"Topics: {self.n_topics}\n")
        
        # Load emails
        emails = self.load_other_emails()
        
        if len(emails) == 0:
            print("❌ No 'other' emails found")
            return
        
        # Extract topics
        if use_nmf:
            topics, doc_topics, documents = self.extract_topics_nmf(emails, self.n_topics)
        else:
            topics, doc_topics, documents = self.extract_topics_lda(emails, self.n_topics)
        
        # Print topics
        print("\n" + "=" * 70)
        print("📋 Discovered Topics:")
        print("=" * 70)
        for topic in topics:
            print(f"\n{topic['id']}. {topic['name'].upper()}")
            print(f"   Keywords: {', '.join(topic['keywords'][:8])}")
        
        # Analyze trends
        trends = self.analyze_trends(emails, doc_topics)
        
        print("\n" + "=" * 70)
        print("📈 Recent Trends (Last 6 Months):")
        print("=" * 70)
        for month in sorted(trends.keys())[-6:]:
            data = trends[month]
            print(f"\n{month}: {data['total_emails']} emails")
            top_topics = sorted(
                data['topic_distribution'].items(),
                key=lambda x: x[1],
                reverse=True
            )[:3]
            for topic_id, count in top_topics:
                topic_name = topics[topic_id]['name']
                print(f"   • {topic_name}: {count} emails")
        
        # Analyze top senders
        top_senders = self.analyze_senders(emails, doc_topics, top_n=20)
        
        print("\n" + "=" * 70)
        print("📬 Top 10 Senders:")
        print("=" * 70)
        for i, sender in enumerate(top_senders[:10], 1):
            topic_name = topics[sender['dominant_topic_id']]['name']
            print(f"{i}. {sender['sender_email'][:50]}")
            print(f"   {sender['email_count']} emails • Topic: {topic_name}")
        
        # Save results
        self.save_results(topics, trends, top_senders)
        
        print("\n" + "=" * 70)
        print("✅ Analysis Complete!")
        print("=" * 70)
        print(f"\nView results at: http://localhost:5000/")
        
        return {
            'topics': topics,
            'trends': trends,
            'top_senders': top_senders
        }


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Analyze email topics and trends')
    parser.add_argument('--topics', type=int, default=10, help='Number of topics to extract (default: 10)')
    parser.add_argument('--method', choices=['lda', 'nmf'], default='lda', help='Topic modeling method (default: lda)')
    
    args = parser.parse_args()
    
    analyzer = EmailTopicAnalyzer(n_topics=args.topics)
    analyzer.run_analysis(use_nmf=(args.method == 'nmf'))


if __name__ == '__main__':
    main()
