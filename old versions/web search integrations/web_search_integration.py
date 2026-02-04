"""
Example: Web Search Integration
Shows how to integrate with search APIs to find conference brochures
"""

import requests
import json
from typing import List, Dict
import os

class WebSearchIntegration:
    """
    Example implementations for various search APIs
    Replace API keys with your own
    """
    
    def __init__(self):
        # Load API keys from environment variables (recommended)
        self.google_api_key = os.getenv('GOOGLE_API_KEY')
        self.google_cse_id = os.getenv('GOOGLE_CSE_ID')
        self.bing_api_key = os.getenv('BING_API_KEY')
    
    def google_custom_search(self, query: str, num_results: int = 10) -> List[Dict]:
        """
        Search using Google Custom Search API
        Sign up: https://developers.google.com/custom-search
        """
        if not self.google_api_key or not self.google_cse_id:
            print("Google API credentials not found in environment variables")
            return []
        
        base_url = "https://www.googleapis.com/customsearch/v1"
        
        params = {
            'key': self.google_api_key,
            'cx': self.google_cse_id,
            'q': query,
            'num': min(num_results, 10),  # Max 10 per request
            'fileType': 'pdf'  # Only search for PDFs
        }
        
        try:
            response = requests.get(base_url, params=params)
            if response.status_code == 200:
                data = response.json()
                results = []
                
                for item in data.get('items', []):
                    results.append({
                        'title': item.get('title'),
                        'url': item.get('link'),
                        'snippet': item.get('snippet'),
                        'source': 'google'
                    })
                
                return results
        except Exception as e:
            print(f"Google search error: {e}")
        
        return []
    
    def bing_web_search(self, query: str, num_results: int = 10) -> List[Dict]:
        """
        Search using Bing Web Search API
        Sign up: https://azure.microsoft.com/en-us/services/cognitive-services/bing-web-search-api/
        """
        if not self.bing_api_key:
            print("Bing API key not found in environment variables")
            return []
        
        base_url = "https://api.bing.microsoft.com/v7.0/search"
        
        headers = {
            'Ocp-Apim-Subscription-Key': self.bing_api_key
        }
        
        params = {
            'q': f'{query} filetype:pdf',
            'count': num_results,
            'mkt': 'en-US'
        }
        
        try:
            response = requests.get(base_url, headers=headers, params=params)
            if response.status_code == 200:
                data = response.json()
                results = []
                
                for item in data.get('webPages', {}).get('value', []):
                    if item.get('url', '').lower().endswith('.pdf'):
                        results.append({
                            'title': item.get('name'),
                            'url': item.get('url'),
                            'snippet': item.get('snippet'),
                            'source': 'bing'
                        })
                
                return results
        except Exception as e:
            print(f"Bing search error: {e}")
        
        return []
    
    def duckduckgo_search(self, query: str) -> List[Dict]:
        """
        DuckDuckGo search (no API key required, but limited)
        Note: This is a simple implementation and may not be as reliable
        """
        # Note: DDG doesn't have an official API for web search
        # This is an example using the duckduckgo_search library
        try:
            from duckduckgo_search import DDGS
            
            results = []
            with DDGS() as ddgs:
                search_results = ddgs.text(f'{query} filetype:pdf', max_results=10)
                
                for item in search_results:
                    if item.get('link', '').lower().endswith('.pdf'):
                        results.append({
                            'title': item.get('title'),
                            'url': item.get('link'),
                            'snippet': item.get('body'),
                            'source': 'duckduckgo'
                        })
            
            return results
        except ImportError:
            print("Install duckduckgo-search: pip install duckduckgo-search")
            return []
        except Exception as e:
            print(f"DuckDuckGo search error: {e}")
            return []


def search_for_conference_pdfs(conferences: List[str], years: List[int]) -> Dict:
    """
    Main function to search for conference PDFs using available APIs
    """
    searcher = WebSearchIntegration()
    all_results = {}
    
    for conference in conferences:
        all_results[conference] = {}
        
        for year in years:
            print(f"\nSearching: {conference} {year}")
            query = f"{conference} {year} brochure program PDF"
            
            results = []
            
            # Try Google first (if available)
            google_results = searcher.google_custom_search(query)
            if google_results:
                results.extend(google_results)
                print(f"  Found {len(google_results)} results from Google")
            
            # Try Bing (if available)
            bing_results = searcher.bing_web_search(query)
            if bing_results:
                results.extend(bing_results)
                print(f"  Found {len(bing_results)} results from Bing")
            
            # Try DuckDuckGo as fallback
            if not results:
                ddg_results = searcher.duckduckgo_search(query)
                results.extend(ddg_results)
                print(f"  Found {len(ddg_results)} results from DuckDuckGo")
            
            all_results[conference][year] = results
    
    return all_results


def save_search_results(results: Dict, filename: str = 'search_results.json'):
    """Save search results to JSON file"""
    with open(filename, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"\nSearch results saved to {filename}")


def extract_pdf_urls(results: Dict) -> List[str]:
    """Extract unique PDF URLs from search results"""
    pdf_urls = set()
    
    for conference, years in results.items():
        for year, search_results in years.items():
            for result in search_results:
                url = result.get('url')
                if url and url.lower().endswith('.pdf'):
                    pdf_urls.add(url)
    
    return list(pdf_urls)


def main():
    """
    Example usage of web search integration
    """
    print("="*60)
    print("WEB SEARCH INTEGRATION FOR CONFERENCE PDF DISCOVERY")
    print("="*60)
    
    # Check for API keys
    print("\nChecking for API keys...")
    if os.getenv('GOOGLE_API_KEY'):
        print("✓ Google API key found")
    else:
        print("✗ Google API key not found (set GOOGLE_API_KEY environment variable)")
    
    if os.getenv('BING_API_KEY'):
        print("✓ Bing API key found")
    else:
        print("✗ Bing API key not found (set BING_API_KEY environment variable)")
    
    # Define conferences and years
    conferences = [
        "OSET",
        "AAOS Annual Meeting",
        "NASS Annual Meeting"
    ]
    
    years = [2022, 2023, 2024]
    
    print(f"\nSearching for {len(conferences)} conferences across {len(years)} years...")
    print("\nNote: If no API keys are configured, only DuckDuckGo will be used")
    print("which may have limited results.\n")
    
    # Perform searches
    results = search_for_conference_pdfs(conferences, years)
    
    # Save results
    save_search_results(results)
    
    # Extract unique PDF URLs
    pdf_urls = extract_pdf_urls(results)
    
    print("\n" + "="*60)
    print(f"SUMMARY")
    print("="*60)
    print(f"Total unique PDF URLs found: {len(pdf_urls)}")
    
    if pdf_urls:
        print("\nSample URLs found:")
        for url in list(pdf_urls)[:5]:
            print(f"  - {url}")
    
    # Save PDF URLs to file
    with open('discovered_pdf_urls.txt', 'w') as f:
        for url in sorted(pdf_urls):
            f.write(url + '\n')
    
    print("\nPDF URLs saved to: discovered_pdf_urls.txt")
    print("\nNext step: Use these URLs with main.py")


if __name__ == "__main__":
    # Example: Set API keys via environment variables before running
    # export GOOGLE_API_KEY="your_key_here"
    # export GOOGLE_CSE_ID="your_cse_id_here"
    # export BING_API_KEY="your_key_here"
    
    main()
