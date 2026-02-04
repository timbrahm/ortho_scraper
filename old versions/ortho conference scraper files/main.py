"""
Orthopedic Conference Brochure Scraper
Searches for conference brochures, downloads PDFs, extracts physician names,
and optionally looks up NPI numbers.
"""

import requests
from bs4 import BeautifulSoup
import re
import time
from urllib.parse import urljoin, urlparse
import PyPDF2
import io
from typing import List, Dict, Set
import json
from datetime import datetime

class ConferenceScraper:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        self.found_pdfs = set()
        self.physicians_data = []
        
    def search_conference_websites(self, conference_names: List[str], 
                                   years: List[int] = None) -> List[str]:
        """
        Search for conference brochure URLs using various strategies
        """
        if years is None:
            current_year = datetime.now().year
            years = list(range(current_year - 5, current_year + 1))
        
        pdf_urls = []
        
        for conference in conference_names:
            for year in years:
                # Strategy 1: Direct web search patterns
                search_queries = [
                    f"{conference} {year} brochure PDF",
                    f"{conference} {year} attendee list",
                    f"{conference} {year} faculty speakers",
                    f"{conference} {year} program PDF"
                ]
                
                print(f"Searching for: {conference} {year}")
                
                # You would integrate with a search API here or use web_search
                # For now, we'll focus on direct website crawling
                
        return pdf_urls
    
    def crawl_conference_site(self, base_url: str, max_depth: int = 2) -> Set[str]:
        """
        Crawl a conference website to find PDF brochures
        """
        print(f"Crawling {base_url}...")
        visited = set()
        to_visit = [(base_url, 0)]
        pdf_urls = set()
        
        while to_visit:
            url, depth = to_visit.pop(0)
            
            if url in visited or depth > max_depth:
                continue
                
            try:
                # Respect rate limiting
                time.sleep(1)
                
                response = self.session.get(url, timeout=10)
                visited.add(url)
                
                if response.status_code != 200:
                    continue
                
                # Check if it's a PDF
                if 'application/pdf' in response.headers.get('Content-Type', ''):
                    pdf_urls.add(url)
                    print(f"  Found PDF: {url}")
                    continue
                
                # Parse HTML for links
                soup = BeautifulSoup(response.content, 'html.parser')
                
                # Find all links
                for link in soup.find_all('a', href=True):
                    href = link['href']
                    full_url = urljoin(url, href)
                    
                    # Check for PDF links
                    if href.lower().endswith('.pdf') or 'brochure' in href.lower():
                        pdf_urls.add(full_url)
                        print(f"  Found PDF: {full_url}")
                    elif depth < max_depth and urlparse(full_url).netloc == urlparse(base_url).netloc:
                        # Only follow links on the same domain
                        if 'brochure' in href.lower() or 'program' in href.lower() or 'attendee' in href.lower():
                            to_visit.append((full_url, depth + 1))
                            
            except Exception as e:
                print(f"  Error crawling {url}: {str(e)}")
                
        return pdf_urls
    
    def download_and_extract_pdf_text(self, pdf_url: str) -> str:
        """
        Download a PDF and extract its text content
        """
        try:
            print(f"Downloading PDF: {pdf_url}")
            response = self.session.get(pdf_url, timeout=30)
            
            if response.status_code == 200:
                pdf_file = io.BytesIO(response.content)
                pdf_reader = PyPDF2.PdfReader(pdf_file)
                
                text = ""
                for page in pdf_reader.pages:
                    text += page.extract_text() + "\n"
                
                return text
        except Exception as e:
            print(f"  Error extracting PDF text: {str(e)}")
        
        return ""
    
    def extract_physician_names(self, text: str) -> List[str]:
        """
        Extract potential physician names from text
        Uses patterns like "Dr.", "MD", "DO", etc.
        """
        physicians = []
        
        # Pattern 1: Dr. FirstName LastName, MD/DO
        pattern1 = r'(?:Dr\.|Doctor)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s*,?\s*(?:MD|DO|M\.D\.|D\.O\.)?'
        matches1 = re.findall(pattern1, text)
        physicians.extend(matches1)
        
        # Pattern 2: FirstName LastName, MD/DO
        pattern2 = r'([A-Z][a-z]+\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s*,\s*(?:MD|DO|M\.D\.|D\.O\.)'
        matches2 = re.findall(pattern2, text)
        physicians.extend(matches2)
        
        # Pattern 3: LastName, FirstName format with MD/DO
        pattern3 = r'([A-Z][a-z]+),\s+([A-Z][a-z]+(?:\s+[A-Z]\.)?)\s*,?\s*(?:MD|DO|M\.D\.|D\.O\.)'
        matches3 = re.findall(pattern3, text)
        physicians.extend([f"{first} {last}" for last, first in matches3])
        
        # Remove duplicates while preserving order
        seen = set()
        unique_physicians = []
        for name in physicians:
            name_clean = re.sub(r'\s+', ' ', name.strip())
            if name_clean and name_clean not in seen:
                seen.add(name_clean)
                unique_physicians.append(name_clean)
        
        return unique_physicians
    
    def lookup_npi(self, physician_name: str, specialty: str = "orthopaedic surgery") -> List[Dict]:
        """
        Look up physician NPI using the NPPES NPI Registry API
        https://npiregistry.cms.hhs.gov/api/
        """
        base_url = "https://npiregistry.cms.hhs.gov/api/"
        
        try:
            # Split name into parts
            name_parts = physician_name.split()
            if len(name_parts) >= 2:
                first_name = name_parts[0]
                last_name = name_parts[-1]
                
                params = {
                    'version': '2.1',
                    'first_name': first_name,
                    'last_name': last_name,
                    'taxonomy_description': specialty,
                    'limit': 10
                }
                
                response = self.session.get(base_url, params=params, timeout=10)
                
                if response.status_code == 200:
                    data = response.json()
                    results = []
                    
                    if data.get('result_count', 0) > 0:
                        for result in data.get('results', []):
                            npi_info = {
                                'npi': result.get('number'),
                                'name': f"{result['basic']['first_name']} {result['basic']['last_name']}",
                                'credential': result['basic'].get('credential', ''),
                                'taxonomies': [t['desc'] for t in result.get('taxonomies', [])],
                                'addresses': result.get('addresses', [])
                            }
                            results.append(npi_info)
                    
                    return results
                    
        except Exception as e:
            print(f"  Error looking up NPI for {physician_name}: {str(e)}")
        
        return []
    
    def save_results(self, filename: str = 'physicians_data.json'):
        """
        Save extracted physician data to JSON file
        """
        with open(filename, 'w') as f:
            json.dump(self.physicians_data, f, indent=2)
        print(f"Results saved to {filename}")


def main():
    """
    Example usage of the conference scraper
    """
    scraper = ConferenceScraper()
    
    # Define conference websites to crawl
    conference_sites = [
        "https://oset.org/",
        "https://www.aaos.org/education/meetings/",
        "https://www.nass.org/meetings/",
        "https://www.srs.org/meetings",
        "https://www.aossm.org/meetings",
        "https://www.spine.org/meetings",
        "https://www.isass.org/meetings/",

    ]
    
    # Known conferences to search for
    conference_names = [
        "OSET",
        "NASS Annual Meeting",
        "AAOS Annual Meeting",
        "North American Spine Society",
        "International Society for the Advancement of Spine Surgery"
    ]
    
    all_pdfs = set()
    
    # Method 1: Crawl known conference websites
    for site in conference_sites:
        pdfs = scraper.crawl_conference_site(site, max_depth=3)
        all_pdfs.update(pdfs)
    
    print(f"\nFound {len(all_pdfs)} PDF documents")
    
    # Process each PDF
    for pdf_url in all_pdfs:
        print(f"\nProcessing: {pdf_url}")
        
        # Extract text from PDF
        text = scraper.download_and_extract_pdf_text(pdf_url)
        
        if text:
            # Extract physician names
            physicians = scraper.extract_physician_names(text)
            print(f"  Found {len(physicians)} potential physicians")
            
            # Look up NPI for each physician
            for physician in physicians:
                print(f"  Looking up NPI for: {physician}")
                npi_results = scraper.lookup_npi(physician)
                
                if npi_results:
                    for npi_info in npi_results:
                        physician_data = {
                            'name': physician,
                            'source_pdf': pdf_url,
                            'npi_data': npi_info,
                            'extracted_date': datetime.now().isoformat()
                        }
                        scraper.physicians_data.append(physician_data)
                        print(f"    Found NPI: {npi_info['npi']}")
                else:
                    # Store even without NPI for manual review
                    physician_data = {
                        'name': physician,
                        'source_pdf': pdf_url,
                        'npi_data': None,
                        'extracted_date': datetime.now().isoformat()
                    }
                    scraper.physicians_data.append(physician_data)
                
                # Rate limiting for NPI API
                time.sleep(0.5)
    
    # Save results
    scraper.save_results('orthopedic_physicians.json')
    
    print(f"\n{'='*50}")
    print(f"Total physicians found: {len(scraper.physicians_data)}")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
