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
        
        # Find property cards
        cards = soup.select('.srp_card_container')
        
        if not cards:
            # Try alternative selectors
            alternative_selectors = [
                'div[class*="property"]',
                'div[class*="listing"]',
                'article',
                'div[class*="card"]'
            ]
            
            for selector in alternative_selectors:
                cards = soup.select(selector)
                if cards:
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
        # Try multiple selectors for title
        selectors = [
            'h2',
            'h3',
            '.title',
            '[class*="title"]',
            '[class*="heading"]',
            'a[class*="title"]'
        ]
        
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                title = element.get_text(strip=True)
                if title:
                    return title
        
        return None
    
    def _extract_price(self, card: Tag) -> Optional[str]:
        """Extract property price.
        
        Args:
            card: Property card element
            
        Returns:
            Price string or None
        """
        # Look for price patterns
        price_patterns = [
            r'₹[\d,]+',
            r'Rs\.?\s*[\d,]+',
            r'INR\s*[\d,]+'
        ]
        
        # Try specific selectors first
        selectors = [
            '[class*="price"]',
            '[class*="rent"]',
            'span.price',
            'div.price',
            '.amount'
        ]
        
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                text = element.get_text(strip=True)
                for pattern in price_patterns:
                    match = re.search(pattern, text)
                    if match:
                        return match.group(0)
        
        # Fallback: search entire card text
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
        selectors = [
            '[class*="location"]',
            '[class*="locality"]',
            '[class*="address"]',
            '.location',
            '.area',
            'span[class*="location"]'
        ]
        
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                location = element.get_text(strip=True)
                if location:
                    return location
        
        return None
    
    def _extract_property_type(self, card: Tag) -> Optional[str]:
        """Extract property type (1BHK, 2BHK, etc.).
        
        Args:
            card: Property card element
            
        Returns:
            Property type string or None
        """
        # Look for BHK patterns
        bhk_pattern = r'\d+\s*BHK'
        
        # Try specific selectors
        selectors = [
            '[class*="type"]',
            '[class*="bhk"]',
            '.property-type',
            'span[class*="config"]'
        ]
        
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                text = element.get_text(strip=True)
                match = re.search(bhk_pattern, text, re.IGNORECASE)
                if match:
                    return match.group(0)
        
        # Fallback: search entire card
        card_text = card.get_text()
        match = re.search(bhk_pattern, card_text, re.IGNORECASE)
        if match:
            return match.group(0)
        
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
        
        card_text = card.get_text().lower()
        
        for keyword in furnishing_keywords:
            if keyword in card_text:
                return keyword.title()
        
        # Try specific selectors
        selectors = [
            '[class*="furnish"]',
            '[class*="amenity"]',
            '.furnishing'
        ]
        
        for selector in selectors:
            element = card.select_one(selector)
            if element:
                text = element.get_text(strip=True).lower()
                for keyword in furnishing_keywords:
                    if keyword in text:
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
        # Look for links in the card
        link = card.find('a', href=True)
        
        if link and link.get('href'):
            href = link['href']
            # Resolve relative URLs
            full_url = urljoin(base_url, href)
            return full_url
        
        return None
