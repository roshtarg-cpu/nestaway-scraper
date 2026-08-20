"""Main actor logic for scraping Nestaway.com."""
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from apify import Actor
import os
from bs4 import BeautifulSoup

from .parser import PropertyParser


async def fetch_with_retry(
    client: httpx.AsyncClient, 
    url: str, 
    max_retries: int = 3
) -> Optional[str]:
    """Fetch URL with retry logic.
    
    Args:
        client: httpx async client
        url: URL to fetch
        max_retries: Maximum number of retry attempts
        
    Returns:
        HTML content or None if all retries fail
    """
    for attempt in range(max_retries):
        try:
            response = await client.get(url, follow_redirects=True, timeout=30.0)
            response.raise_for_status()
            return response.text
        except Exception as e:
            Actor.log.warning(
                f"Attempt {attempt + 1}/{max_retries} failed for {url}: {e}"
            )
            if attempt < max_retries - 1:
                await asyncio.sleep(2 ** attempt)  # Exponential backoff
            else:
                Actor.log.error(f"All retries failed for {url}")
                return None


async def extract_pagination_urls(
    soup: BeautifulSoup, 
    base_url: str
) -> List[str]:
    """Extract pagination URLs from the page.
    
    Args:
        soup: BeautifulSoup object
        base_url: Base URL for resolving relative URLs
        
    Returns:
        List of pagination URLs
    """
    pagination_urls = []
    
    # Look for common pagination patterns
    pagination_selectors = [
        'a.pagination',
        'a[aria-label*="page"]',
        'nav a',
        'div.pagination a',
        'ul.pagination a'
    ]
    
    for selector in pagination_selectors:
        links = soup.select(selector)
        for link in links:
            href = link.get('href')
            if href:
                full_url = urljoin(base_url, href)
                if full_url not in pagination_urls:
                    pagination_urls.append(full_url)
    
    return pagination_urls


async def main() -> None:
    """Main actor entry point."""
    async with Actor:
        # Get input
        actor_input = await Actor.get_input() or {}
        start_urls = actor_input.get('startUrls', [
            {'url': 'https://www.nestaway.com/bangalore/properties-in-bangalore'}
        ])
        max_results = actor_input.get('maxResults', 100)
        proxy_config = actor_input.get('proxyConfiguration', {})
        
        Actor.log.info(f"Starting scraper with max results: {max_results}")
        Actor.log.info(f"Start URLs: {start_urls}")
        
        # Setup proxy
        proxy_url = None
        if proxy_config.get('useApifyProxy'):
            # Use Apify proxy with RESIDENTIAL group
            proxy_password = os.getenv('APIFY_PROXY_PASSWORD')
            if proxy_password:
                proxy_url = f"http://groups-RESIDENTIAL:{proxy_password}@proxy.apify.com:8000"
                Actor.log.info("Using Apify proxy (RESIDENTIAL)")
            else:
                Actor.log.warning("APIFY_PROXY_PASSWORD not found")
        
        # Create HTTP client
        client_config = {
            'follow_redirects': True,
            'timeout': 30.0,
            'headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Accept-Encoding': 'gzip, deflate, br',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1'
            }
        }
        
        if proxy_url:
            client_config['proxy'] = proxy_url
        
        async with httpx.AsyncClient(**client_config) as client:
            parser = PropertyParser()
            results_count = 0
            visited_urls = set()
            urls_to_visit = [item['url'] for item in start_urls]
            
            while urls_to_visit and results_count < max_results:
                url = urls_to_visit.pop(0)
                
                if url in visited_urls:
                    continue
                
                visited_urls.add(url)
                Actor.log.info(f"Scraping: {url}")
                
                # Fetch page
                html = await fetch_with_retry(client, url)
                if not html:
                    continue
                
                # Parse HTML
                soup = BeautifulSoup(html, 'lxml')
                
                # Extract properties
                properties = parser.parse_properties(soup, url)
                Actor.log.info(f"Found {len(properties)} properties on page")
                
                # Push results to dataset
                for prop in properties:
                    if results_count >= max_results:
                        break
                    
                    # Add scraped timestamp
                    prop['scrapedAt'] = datetime.now(timezone.utc).isoformat()
                    
                    await Actor.push_data(prop)
                    results_count += 1
                    
                    if results_count % 10 == 0:
                        Actor.log.info(f"Scraped {results_count} properties so far")
                
                if results_count >= max_results:
                    break
                
                # Extract pagination URLs
                pagination_urls = await extract_pagination_urls(soup, url)
                for page_url in pagination_urls:
                    if page_url not in visited_urls and page_url not in urls_to_visit:
                        urls_to_visit.append(page_url)
                
                # Be polite
                await asyncio.sleep(1)
        
        Actor.log.info(f"Scraping completed. Total properties scraped: {results_count}")
