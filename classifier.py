"""
Enhanced Gmail Email Intelligence System
Multi-purpose email classifier: subscriptions, payments, purchases, invoices, enrollments

Pattern-based detection with confidence scoring for LLM queue routing
"""
import re
from datetime import datetime, timedelta
from typing import Dict, Optional, List, Tuple

# ============================================================================
# ENHANCED PATTERN LIBRARY
# ============================================================================

EMAIL_PATTERNS = {
    # SUBSCRIPTIONS - Recurring services
    'subscription': {
        'keywords': [
            r'subscription', r'renewal', r'renew', r'recurring',
            r'membership', r'premium', r'pro\s+plan', r'auto-?renew',
            r'trial\s+ending', r'expiring\s+soon', r'plan\s+renewal'
        ],
        'senders': [
            'netflix.com', 'spotify.com', 'amazon.com', 'apple.com',
            'google.com', 'microsoft.com', 'adobe.com', 'github.com',
            'dropbox.com', 'namecheap.com', 'godaddy.com',
            'digitalocean.com', 'stripe.com', 'zoom.us', 'slack.com',
            'notion.so', 'cloudflare.com', 'vimeo.com'
        ]
    },
    
    # PAYMENTS - Money sent/received
    'payment': {
        'keywords': [
            r'payment\s+sent', r'payment\s+confirmation', r'paid',
            r'charged', r'debit', r'withdrawal', r'transaction',
            r'thank\s+you\s+for\s+your\s+payment', r'payment\s+received',
            r'payment\s+successful', r'payment\s+processed',
            r'you\s+sent', r'you\s+paid', r'cost', r'debt'
        ],
        'senders': [
            'paypal.com', 'venmo.com', 'zelle.com', 'cashapp.com',
            'stripe.com', 'square.com', 'braintree.com',
            'chase.com', 'bankofamerica.com', 'wellsfargo.com',
            'capital one.com', 'citi.com', 'discover.com'
        ]
    },
    
    # PURCHASES - E-commerce orders
    'purchase': {
        'keywords': [
            r'order\s+confirmation', r'order\s+placed', r'order\s+received',
            r'thank\s+you\s+for\s+your\s+order', r'purchase\s+complete',
            r'shipped', r'out\s+for\s+delivery', r'delivered',
            r'tracking\s+number', r'delivery\s+update',
            r'your\s+order\s+#', r'buy', r'bought', r'purchased'
        ],
        'senders': [
            'amazon.com', 'ebay.com', 'walmart.com', 'target.com',
            'bestbuy.com', 'etsy.com', 'shopify.com',
            'aliexpress.com', 'wish.com', 'costco.com'
        ]
    },
    
    # INVOICES - Bills to pay
    'invoice': {
        'keywords': [
            r'invoice', r'bill', r'statement', r'amount\s+due',
            r'payment\s+due', r'balance\s+due', r'overdue',
            r'please\s+pay', r'payment\s+reminder', r'final\s+notice'
        ],
        'senders': [
            'invoice', 'billing', 'accounts', 'finance',
            'utility', 'electric', 'water', 'gas', 'internet'
        ]
    },
    
    # ENROLLMENTS - New account registrations
    'enrollment': {
        'keywords': [
            r'welcome', r'verify\s+your\s+email', r'account\s+created',
            r'confirm\s+your\s+email', r'activate\s+your\s+account',
            r'registration\s+successful', r'signed\s+up',
            r'complete\s+your\s+registration', r'verify\s+account',
            r'new\s+account', r'account\s+activation'
        ],
        'senders': [
            'noreply@', 'hello@', 'support@', 'welcome@',
            'no-reply@', 'notification@', 'info@'
        ]
    }
}

# Cost extraction patterns (enhanced)
COST_PATTERNS = [
    r'\$(\d+(?:\.\d{2})?)\s*(?:USD|per\s+month|\/mo|monthly|annual|yearly)',
    r'(?:total|amount|charged|price|cost|paid|debt)[\s:]+\$(\d+(?:\.\d{2})?)',
    r'(\d+(?:\.\d{2})?)\s*(?:USD|dollars)',
    r'[\$€£¥](\d+(?:,\d{3})*(?:\.\d{2})?)',
    r'amount[:]\s*\$?(\d+(?:\.\d{2})?)',
]

# Frequency detection (enhanced)
FREQUENCY_KEYWORDS = {
    'monthly': ['monthly', 'per month', '/mo', 'every month', 'each month'],
    'annual': ['annual', 'yearly', 'per year', '/yr', 'every year', 'each year', 'annually'],
    'quarterly': ['quarterly', 'every 3 months', '3 months', 'quarter'],
    'weekly': ['weekly', 'per week', '/wk', 'every week'],
    'biweekly': ['bi-weekly', 'biweekly', 'every 2 weeks', 'twice a month'],
    'one-time': ['one-time', 'one time', 'single', 'once']
}

# Enhanced category mapping
CATEGORY_MAPPING = {
    # Subscriptions
    'streaming': ['netflix', 'spotify', 'hulu', 'disney', 'hbo', 'youtube', 'vimeo', 'apple music', 'amazon prime', 'peacock'],
    'cloud': ['aws', 'azure', 'google cloud', 'digitalocean', 'linode', 'vultr', 'heroku', 'vercel'],
    'domains': ['namecheap', 'godaddy', 'cloudflare', 'domain', 'dns'],
    'development': ['github', 'gitlab', 'bitbucket', 'stackoverflow', 'jetbrains', 'visual studio'],
    'productivity': ['notion', 'evernote', 'todoist', 'trello', 'asana', 'slack', 'zoom', 'microsoft 365', 'google workspace'],
    'utilities': ['dropbox', 'icloud', 'onedrive', 'backblaze', 'lastpass', '1password'],
    'finance': ['paypal', 'stripe', 'quickbooks', 'mint'],
    
    # Purchases
    'electronics': ['bestbuy', 'newegg', 'microcenter', 'apple store'],
    'clothing': ['nike', 'adidas', 'zara', 'h&m', 'gap', 'old navy'],
    'home': ['ikea', 'wayfair', 'home depot', 'lowes', 'bed bath'],
    'groceries': ['walmart', 'target', 'kroger', 'safeway', 'whole foods', 'instacart'],
    'shopping': ['amazon', 'ebay', 'etsy', 'aliexpress', 'wish'],
    
    # Utilities
    'utility_electric': ['electric', 'power', 'energy', 'pge', 'sce'],
    'utility_water': ['water', 'sewer'],
    'utility_gas': ['gas', 'natural gas'],
    'utility_internet': ['internet', 'comcast', 'xfinity', 'spectrum', 'att', 'verizon'],
    'utility_phone': ['phone', 'mobile', 'cellular', 't-mobile', 'sprint']
}


class EnhancedEmailClassifier:
    """
    Multi-purpose email classifier with confidence scoring
    Routes low-confidence emails to LLM queue
    """
    
    def __init__(self, confidence_threshold: float = 0.70):
        """
        Args:
            confidence_threshold: Emails below this confidence go to LLM queue (default: 0.70)
        """
        self.confidence_threshold = confidence_threshold
        self.detected_items = []
    
    def classify_email(self, email_data: Dict) -> Dict:
        """
        Main classification method - determines email type and extracts data
        
        Returns:
            {
                'email_type': 'subscription' | 'payment' | 'purchase' | 'invoice' | 'enrollment' | 'other',
                'confidence': 0.0-1.0,
                'needs_llm_review': bool,
                'extracted_data': {...},
                'classification_reasons': [str]
            }
        """
        subject = email_data.get('subject', '').lower()
        sender = email_data.get('sender', '').lower()
        body = email_data.get('body', '').lower()
        
        # Score each email type
        scores = {}
        reasons = {}
        
        for email_type, patterns in EMAIL_PATTERNS.items():
            score, type_reasons = self._score_email_type(subject, sender, body, patterns)
            scores[email_type] = score
            reasons[email_type] = type_reasons
        
        # Find best match
        best_type = max(scores, key=scores.get)
        best_score = scores[best_type]
        
        # Determine if needs LLM review
        needs_llm = best_score < self.confidence_threshold
        
        # Extract data based on type
        extracted_data = self._extract_data_for_type(
            best_type, email_data, subject, sender, body
        )
        
        return {
            'email_type': best_type if best_score > 0.3 else 'other',
            'confidence': best_score,
            'needs_llm_review': needs_llm,
            'extracted_data': extracted_data,
            'classification_reasons': reasons[best_type],
            'all_scores': scores
        }
    
    def _score_email_type(self, subject: str, sender: str, body: str, 
                          patterns: Dict) -> Tuple[float, List[str]]:
        """
        Score how well an email matches a specific type
        
        Returns:
            (confidence_score, [reasons])
        """
        score = 0.0
        reasons = []
        max_score = 0.0
        
        # Keyword matching (0-0.5 points)
        keyword_matches = 0
        for keyword_pattern in patterns['keywords']:
            if re.search(keyword_pattern, subject, re.IGNORECASE):
                keyword_matches += 2  # Subject matches worth more
                reasons.append(f"Subject keyword: {keyword_pattern}")
            if re.search(keyword_pattern, body, re.IGNORECASE):
                keyword_matches += 1
                reasons.append(f"Body keyword: {keyword_pattern}")
        
        keyword_score = min(keyword_matches * 0.1, 0.5)
        score += keyword_score
        max_score += 0.5
        
        # Sender matching (0-0.3 points)
        sender_matches = 0
        for sender_pattern in patterns['senders']:
            if sender_pattern in sender:
                sender_matches += 1
                reasons.append(f"Sender match: {sender_pattern}")
        
        sender_score = min(sender_matches * 0.3, 0.3)
        score += sender_score
        max_score += 0.3
        
        # Cost presence (0-0.2 points) - indicates financial transaction
        if self._extract_cost(body):
            score += 0.2
            max_score += 0.2
            reasons.append("Cost amount detected")
        
        # Normalize to 0-1
        if max_score > 0:
            score = score / max_score
        
        return (score, reasons)
    
    def _extract_data_for_type(self, email_type: str, email_data: Dict,
                                subject: str, sender: str, body: str) -> Dict:
        """Extract relevant data based on email type"""
        
        base_data = {
            'subject': email_data.get('subject', ''),
            'sender': email_data.get('sender', ''),
            'date': email_data.get('date', datetime.now()),
            'email_type': email_type
        }
        
        if email_type == 'subscription':
            return self._extract_subscription_data(email_data, subject, sender, body)
        elif email_type == 'payment':
            return self._extract_payment_data(email_data, subject, sender, body)
        elif email_type == 'purchase':
            return self._extract_purchase_data(email_data, subject, sender, body)
        elif email_type == 'invoice':
            return self._extract_invoice_data(email_data, subject, sender, body)
        elif email_type == 'enrollment':
            return self._extract_enrollment_data(email_data, subject, sender, body)
        
        return base_data
    
    def _extract_subscription_data(self, email_data: Dict, subject: str, 
                                   sender: str, body: str) -> Dict:
        """Extract subscription-specific data"""
        service_name = self._extract_service_name(subject, sender, body)
        cost = self._extract_cost(body)
        frequency = self._detect_frequency(subject, body)
        category = self._categorize_service(service_name, sender)
        
        return {
            'service_name': service_name,
            'cost_amount': cost or 0.0,
            'cost_frequency': frequency,
            'category': category,
            'renewal_date': self._estimate_renewal_date(email_data.get('date'), frequency),
            'status': 'active',
            'url': self._extract_url(body, sender),
            'notes': f"Auto-detected from: {subject[:100]}"
        }
    
    def _extract_payment_data(self, email_data: Dict, subject: str,
                              sender: str, body: str) -> Dict:
        """Extract payment-specific data"""
        amount = self._extract_cost(body)
        recipient = self._extract_recipient(subject, body)
        payment_method = self._extract_payment_method(body)
        
        return {
            'amount': amount or 0.0,
            'recipient': recipient,
            'payment_method': payment_method,
            'transaction_date': email_data.get('date'),
            'category': self._categorize_payment(subject, body),
            'description': subject
        }
    
    def _extract_purchase_data(self, email_data: Dict, subject: str,
                               sender: str, body: str) -> Dict:
        """Extract purchase-specific data"""
        store_name = self._extract_store_name(sender, subject)
        order_id = self._extract_order_id(subject, body)
        total = self._extract_cost(body)
        
        return {
            'store_name': store_name,
            'order_id': order_id,
            'total_amount': total or 0.0,
            'purchase_date': email_data.get('date'),
            'shipping_status': self._detect_shipping_status(subject, body),
            'tracking_number': self._extract_tracking_number(body),
            'category': self._categorize_purchase(store_name, subject)
        }
    
    def _extract_invoice_data(self, email_data: Dict, subject: str,
                              sender: str, body: str) -> Dict:
        """Extract invoice-specific data"""
        invoice_number = self._extract_invoice_number(subject, body)
        amount_due = self._extract_cost(body)
        due_date = self._extract_due_date(subject, body, email_data.get('date'))
        
        return {
            'invoice_number': invoice_number,
            'amount_due': amount_due or 0.0,
            'due_date': due_date,
            'biller_name': self._extract_biller_name(sender, subject),
            'invoice_date': email_data.get('date'),
            'payment_status': 'unpaid',
            'category': self._categorize_invoice(sender, subject)
        }
    
    def _extract_enrollment_data(self, email_data: Dict, subject: str,
                                 sender: str, body: str) -> Dict:
        """Extract enrollment/registration data"""
        service_name = self._extract_service_name(subject, sender, body)
        
        return {
            'service_name': service_name,
            'service_domain': self._extract_domain(sender),
            'registered_email': email_data.get('recipient', ''),
            'registration_date': email_data.get('date'),
            'account_type': self._detect_account_type(subject, body),
            'account_status': 'active',
            'category': self._categorize_service(service_name, sender)
        }
    
    # ========================================================================
    # HELPER EXTRACTION METHODS (from original + new ones)
    # ========================================================================
    
    def _extract_cost(self, text: str) -> Optional[float]:
        """Extract dollar amount from text"""
        if not text:
            return None
        
        for pattern in COST_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    amount_str = match.group(1).replace(',', '')
                    amount = float(amount_str)
                    if 0 < amount < 100000:
                        return amount
                except (ValueError, IndexError):
                    continue
        return None
    
    def _detect_frequency(self, subject: str, body: str) -> str:
        """Detect billing frequency"""
        text = (subject + ' ' + (body or '')).lower()
        
        for freq, keywords in FREQUENCY_KEYWORDS.items():
            for keyword in keywords:
                if keyword in text:
                    return freq
        return 'monthly'
    
    def _extract_service_name(self, subject: str, sender: str, body: str) -> str:
        """Extract service/company name"""
        # Try from sender domain
        domain_match = re.search(r'@([a-zA-Z0-9-]+)\.[a-zA-Z]+', sender)
        if domain_match:
            domain = domain_match.group(1).replace('-', ' ')
            # Known services map
            known_services = {
                'netflix': 'Netflix', 'spotify': 'Spotify', 'amazon': 'Amazon',
                'google': 'Google', 'apple': 'Apple', 'microsoft': 'Microsoft',
                'github': 'GitHub', 'paypal': 'PayPal'
            }
            for key, name in known_services.items():
                if key in domain.lower():
                    return name
            return domain.title()
        
        # Try from subject
        service_patterns = [
            r'(?:from|thank you|welcome to)\s+([A-Z][A-Za-z0-9\s]+?)(?:subscription|membership|order)',
            r'([A-Z][A-Za-z0-9\s]{2,30?})\s+(?:subscription|renewal|invoice|receipt)'
        ]
        for pattern in service_patterns:
            match = re.search(pattern, subject, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                if 3 < len(name) < 30:
                    return name.title()
        
        return "Unknown Service"
    
    def _categorize_service(self, service_name: str, sender: str) -> str:
        """Categorize service"""
        search_text = (service_name + ' ' + sender).lower()
        
        for category, keywords in CATEGORY_MAPPING.items():
            for keyword in keywords:
                if keyword in search_text:
                    return category
        return 'other'
    
    def _extract_url(self, body: str, sender: str) -> Optional[str]:
        """Extract service URL"""
        if not body:
            return None
        
        url_pattern = r'https?://(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z]+)'
        matches = re.findall(url_pattern, body[:2000])  # First 2000 chars
        
        if matches:
            for domain in matches[:5]:
                if not any(skip in domain for skip in ['unsubscribe', 'tracking', 'pixel']):
                    return f"https://{domain}"
        
        # Fallback to sender domain
        sender_match = re.search(r'@([a-zA-Z0-9-]+\.[a-zA-Z]+)', sender)
        if sender_match:
            return f"https://{sender_match.group(1)}"
        
        return None
    
    def _estimate_renewal_date(self, email_date, frequency: str) -> str:
        """Estimate next renewal date"""
        if not email_date:
            email_date = datetime.now()
        elif isinstance(email_date, str):
            try:
                email_date = datetime.fromisoformat(email_date.replace('Z', '+00:00'))
            except:
                email_date = datetime.now()
        
        days_map = {
            'monthly': 30, 'quarterly': 90, 'annual': 365,
            'weekly': 7, 'biweekly': 14, 'one-time': 0
        }
        days = days_map.get(frequency, 30)
        renewal = email_date + timedelta(days=days)
        return renewal.strftime('%Y-%m-%d')
    
    def _extract_recipient(self, subject: str, body: str) -> Optional[str]:
        """Extract payment recipient"""
        patterns = [
            r'(?:to|recipient|paid)\s+([A-Z][A-Za-z0-9\s]+?)(?:\s|$|,|\.|:)',
            r'([A-Z][A-Za-z0-9\s]+?)\s+received\s+your\s+payment'
        ]
        for pattern in patterns:
            match = re.search(pattern, subject + ' ' + body)
            if match:
                return match.group(1).strip()
        return None
    
    def _extract_payment_method(self, body: str) -> Optional[str]:
        """Extract payment method"""
        patterns = [
            r'(PayPal|Venmo|Zelle|Cash App)',
            r'credit\s+card\s+ending\s+in\s+(\d{4})',
            r'(Visa|Mastercard|Amex|Discover)\s+ending\s+in\s+(\d{4})'
        ]
        for pattern in patterns:
            match = re.search(pattern, body, re.IGNORECASE)
            if match:
                return match.group(0)
        return None
    
    def _categorize_payment(self, subject: str, body: str) -> str:
        """Categorize payment"""
        text = (subject + ' ' + body).lower()
        if any(word in text for word in ['bill', 'utility', 'electric', 'water', 'gas']):
            return 'bills'
        elif any(word in text for word in ['shop', 'store', 'purchase']):
            return 'shopping'
        elif any(word in text for word in ['subscription', 'membership']):
            return 'services'
        return 'other'
    
    def _extract_store_name(self, sender: str, subject: str) -> str:
        """Extract store name from email"""
        domain_match = re.search(r'@([a-zA-Z0-9-]+)\.[a-zA-Z]+', sender)
        if domain_match:
            return domain_match.group(1).replace('-', ' ').title()
        return "Unknown Store"
    
    def _extract_order_id(self, subject: str, body: str) -> Optional[str]:
        """Extract order ID"""
        patterns = [
            r'order\s+#?:?\s*([A-Z0-9-]+)',
            r'order\s+number:?\s*([A-Z0-9-]+)',
            r'#([0-9]{3}-[0-9]{7}-[0-9]{7})',  # Amazon format
        ]
        text = subject + ' ' + body
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)
        return None
    
    def _detect_shipping_status(self, subject: str, body: str) -> str:
        """Detect shipping status"""
        text = (subject + ' ' + body).lower()
        if 'delivered' in text:
            return 'delivered'
        elif 'out for delivery' in text:
            return 'in_transit'
        elif 'shipped' in text:
            return 'shipped'
        elif 'order placed' in text or 'order confirmation' in text:
            return 'ordered'
        return 'ordered'
    
    def _extract_tracking_number(self, body: str) -> Optional[str]:
        """Extract tracking number"""
        patterns = [
            r'tracking\s+number:?\s*([A-Z0-9]+)',
            r'track\s+your\s+package:?\s*([A-Z0-9]+)',
            r'1Z[A-Z0-9]{16}',  # UPS format
        ]
        for pattern in patterns:
            match = re.search(pattern, body, re.IGNORECASE)
            if match:
                return match.group(1) if match.lastindex else match.group(0)
        return None
    
    def _categorize_purchase(self, store: str, subject: str) -> str:
        """Categorize purchase"""
        text = (store + ' ' + subject).lower()
        for category, keywords in CATEGORY_MAPPING.items():
            for keyword in keywords:
                if keyword in text:
                    return category
        return 'shopping'
    
    def _extract_invoice_number(self, subject: str, body: str) -> Optional[str]:
        """Extract invoice number"""
        patterns = [
            r'invoice\s+#?:?\s*([A-Z0-9-]+)',
            r'invoice\s+number:?\s*([A-Z0-9-]+)',
            r'INV-\d+'
        ]
        text = subject + ' ' + body
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1) if match.lastindex else match.group(0)
        return None
    
    def _extract_due_date(self, subject: str, body: str, email_date) -> str:
        """Extract or estimate due date"""
        # Look for explicit due date
        date_patterns = [
            r'due\s+date:?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})',
            r'payment\s+due:?\s*(\w+\s+\d{1,2},?\s+\d{4})'
        ]
        text = subject + ' ' + body
        for pattern in date_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                # Would need proper date parsing here
                return match.group(1)
        
        # Default: 30 days from invoice date
        if not email_date:
            email_date = datetime.now()
        elif isinstance(email_date, str):
            try:
                email_date = datetime.fromisoformat(email_date.replace('Z', '+00:00'))
            except:
                email_date = datetime.now()
        
        due = email_date + timedelta(days=30)
        return due.strftime('%Y-%m-%d')
    
    def _extract_biller_name(self, sender: str, subject: str) -> str:
        """Extract biller name"""
        domain_match = re.search(r'@([a-zA-Z0-9-]+)\.[a-zA-Z]+', sender)
        if domain_match:
            return domain_match.group(1).replace('-', ' ').title()
        return "Unknown Biller"
    
    def _categorize_invoice(self, sender: str, subject: str) -> str:
        """Categorize invoice"""
        text = (sender + ' ' + subject).lower()
        for category, keywords in CATEGORY_MAPPING.items():
            if 'utility' in category:
                for keyword in keywords:
                    if keyword in text:
                        return category
        return 'other'
    
    def _extract_domain(self, sender: str) -> Optional[str]:
        """Extract domain from sender"""
        match = re.search(r'@([a-zA-Z0-9-]+\.[a-zA-Z]+)', sender)
        return match.group(1) if match else None
    
    def _detect_account_type(self, subject: str, body: str) -> str:
        """Detect account type from enrollment email"""
        text = (subject + ' ' + body).lower()
        if 'trial' in text:
            return 'trial'
        elif any(word in text for word in ['premium', 'pro', 'paid', 'business']):
            return 'premium'
        return 'free'
