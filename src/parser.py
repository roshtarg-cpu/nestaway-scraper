"""HTML parsing logic for Nestaway.com property listings."""
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag


class PropertyParser:
    """Parser for extracting property data from Nestaway.com pages."""
    
    def __init__(self):
        """Initialize the parser."""
        pass
    
    def parse_properties(self, soup: BeautifulSoup, page_url: str) -> List[Dict[str, Any]]:
        """Parse all property cards from a page.
        
        Args:
            soup: BeautifulSoup object of the page
            page_url: URL of the page being parsed
            
        Returns:
            List of property dictionaries
        """
        properties = []
        
        # Find property cards - Nestaway uses .srp_card_container
        cards = soup.select('.srp_card_container')
        
        # Log for debugging
        from apify import Actor
        Actor.log.info(f'Found {len(cards)} cards with .srp_card_container')
        
        if not cards:
            # Fallback 1: Try common class names
            for selector in ['.property-card', '.card', '[class*="property"]', '[class*="listing"]']:
                cards = soup.select(selector)
                if cards:
                    Actor.log.info(f'Found {len(cards)} cards with {selector}')
                    break
        
        if not cards:
            # Fallback 2: find cards by looking for property links
            # and going up to find the container
            Actor.log.info('Trying link-based fallback')
            links = soup.find_all('a', href=re.compile(r'/houses/'))
            seen_urls = set()
            for link in links:
                href = link.get('href')
                if href and href not in seen_urls:
                    seen_urls.add(href)
                    # Try to find the card container
                    card = link
                    for _ in range(10):  # Go up max 10 levels
                        card = card.find_parent('div')
                        if card and card.get('class'):
                            classes = ' '.join(card.get('class', []))
                            if 'shadow' in classes or 'rounded' in classes:
                                cards.append(card)
                                break
        
        for card in cards:
            prop = self._parse_property_card(card, page_url)
            if prop:
                properties.append(prop)
        
        return properties
    
    def _parse_property_card(self, card: Tag, page_url: str) -> Optional[Dict[str, Any]]:
        """Parse a single property card.
        
        Args:
            card: BeautifulSoup Tag object representing a property card
            page_url: Base URL for resolving relative URLs
            
        Returns:
            Property dictionary or None if parsing fails
        """
        try:
            property_data = {
                'title': self._extract_title(card),
                'price': self._extract_price(card),
                'location': self._extract_location(card),
                'propertyType': self._extract_property_type(card),
                'furnishing': self._extract_furnishing(card),
                'url': self._extract_url(card, page_url),
                'scrapedAt': None  # Will be set by main.py
            }
            
            # Only return if we have at least a title or URL
            if property_data['title'] or property_data['url']:
                return property_data
            
            return None
            
        except Exception as e:
            return None
    
    def _extract_title(self, card: Tag) -> Optional[str]:
        """Extract property title.
        
        Args:
            card: Property card element
            
        Returns:
            Title string or None
        """
        # Nestaway uses <p> with classes: line-clamp-2, font-semibold
        selectors = [
            'p.line-clamp-2.font-semibold',
            'p[class*="line-clamp-2"][class*="font-semibold"]',
            'a[href*="/houses/"] p',
            'h2',
            'h3'
        ]
        
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                title = element.get_text(strip=True)
                if title and len(title) > 5:  # Ensure it's not just whitespace
                    return title
        
        return None
    
    def _extract_price(self, card: Tag) -> Optional[str]:
        """Extract property price.
        
        Args:
            card: Property card element
            
        Returns:
            Price string or None
        """
        # Nestaway uses <p> with class "rupee" for rent prices
        # Pattern: <p class="... rupee ...">35,000</p>
        #          <p class="... text-xs ...">Rent /month</p> or just "Rent"
        
        # Look for elements with "rupee" class followed by "Rent" label
        # BS4 class attribute is a list, so we can check membership directly
        rupee_elements = card.find_all('p', class_='rupee')
        
        # If that doesn't work, try alternative approach
        if not rupee_elements:
            all_p = card.find_all('p')
            rupee_elements = [p for p in all_p if p.get('class') and 'rupee' in p.get('class', [])]
        
        for elem in rupee_elements:
            # Check the next sibling for "Rent" label
            next_elem = elem.find_next_sibling('p')
            if next_elem:
                label_text = next_elem.get_text(strip=True).lower()
                if 'rent' in label_text and 'deposit' not in label_text and 'security' not in label_text:
                    price_text = elem.get_text(strip=True)
                    if price_text:
                        # Add ₹ symbol if not present
                        if not price_text.startswith('₹'):
                            return f"₹{price_text}"
                        return price_text
        
        # Fallback: try generic price patterns
        price_patterns = [
            r'₹[\d,]+',
            r'Rs\.?\s*[\d,]+',
            r'INR\s*[\d,]+'
        ]
        
        card_text = card.get_text()
        for pattern in price_patterns:
            match = re.search(pattern, card_text)
            if match:
                return match.group(0)
        
        return None
    
    def _extract_location(self, card: Tag) -> Optional[str]:
        """Extract property location.
        
        Args:
            card: Property card element
            
        Returns:
            Location string or None
        """
        # Nestaway shows location in:
        # 1. Link to gated community: <a href="/bengaluru/gated-community/...">
        #    <h3>Community Name | X Houses</h3></a>
        # 2. Also in title: "2 BHK ... in Community, Area, City"
        
        # Try finding gated community link
        gated_link = card.find('a', href=re.compile(r'/gated-community/'))
        if gated_link:
            h3 = gated_link.find('h3')
            if h3:
                location = h3.get_text(strip=True)
                # Remove the "| X Houses" part
                location = re.sub(r'\s*\|\s*\d+\s*Houses?', '', location)
                if location:
                    return location
        
        # Try extracting from title
        # Pattern: "... in Community, Area, City"
        title_elem = card.select_one('p.line-clamp-2.font-semibold, p[class*="line-clamp-2"][class*="font-semibold"]')
        if title_elem:
            title_text = title_elem.get_text(strip=True)
            # Look for "in <location>" - handle case where text is concatenated
            match = re.search(r'(?:in|In)([A-Z][^,]+(?:,\s*[^,]+)?)', title_text)
            if match:
                location = match.group(1).strip()
                # Clean up: remove trailing comma and extra spaces
                location = location.rstrip(',').strip()
                # Remove city names at the end
                location = re.sub(r',\s*[Bb]engaluru$', '', location)
                location = re.sub(r',\s*[Bb]angalore$', '', location)
                if location:
                    return location
        
        return None
    
    def _extract_property_type(self, card: Tag) -> Optional[str]:
        """Extract property type (1BHK, 2BHK, STUDIO, etc.).
        
        Args:
            card: Property card element
            
        Returns:
            Property type string or None
        """
        # Property type appears in title
        # Patterns: "2 BHK", "STUDIO", "1 BHK", etc.
        # Note: Text might be concatenated without spaces
        
        # First check title text
        title_elem = card.select_one('p.line-clamp-2.font-semibold, p[class*="line-clamp-2"][class*="font-semibold"]')
        if title_elem:
            title_text = title_elem.get_text(strip=True)
            
            # Check for STUDIO first (case-insensitive, may be concatenated)
            if re.search(r'STUDIO', title_text, re.IGNORECASE):
                return 'STUDIO'
            
            # Check for BHK pattern (with or without space)
            bhk_match = re.search(r'(\d+)\s*BHK', title_text, re.IGNORECASE)
            if bhk_match:
                return f"{bhk_match.group(1)} BHK"
        
        # Fallback: search entire card
        card_text = card.get_text()
        
        if re.search(r'STUDIO', card_text, re.IGNORECASE):
            return 'STUDIO'
        
        bhk_match = re.search(r'(\d+)\s*BHK', card_text, re.IGNORECASE)
        if bhk_match:
            return f"{bhk_match.group(1)} BHK"
        
        return None
    
    def _extract_furnishing(self, card: Tag) -> Optional[str]:
        """Extract furnishing status.
        
        Args:
            card: Property card element
            
        Returns:
            Furnishing status or None
        """
        furnishing_keywords = [
            'fully furnished',
            'semi furnished',
            'unfurnished',
            'furnished'
        ]
        
        # Check title first (most accurate)
        title_elem = card.select_one('p.line-clamp-2.font-semibold, p[class*="line-clamp-2"][class*="font-semibold"]')
        if title_elem:
            title_text = title_elem.get_text().lower()
            for keyword in furnishing_keywords:
                if keyword in title_text:
                    return keyword.title()
        
        # Fallback: search entire card
        card_text = card.get_text().lower()
        for keyword in furnishing_keywords:
            if keyword in card_text:
                return keyword.title()
        
        return None
    
    def _extract_url(self, card: Tag, base_url: str) -> Optional[str]:
        """Extract property URL.
        
        Args:
            card: Property card element
            base_url: Base URL for resolving relative URLs
            
        Returns:
            Property URL or None
        """
        # Look for links to /houses/ pages
        link = card.find('a', href=re.compile(r'/houses/'))
        
        if link and link.get('href'):
            href = link['href']
            # Resolve relative URLs
            full_url = urljoin(base_url, href)
            return full_url
        
        # Fallback: any link in the card
        link = card.find('a', href=True)
        if link and link.get('href'):
            href = link['href']
            full_url = urljoin(base_url, href)
            return full_url
        
        return None
