"""
Data Utilities
Helper functions for cleaning and analyzing extracted physician data
"""

import json
import re
from collections import Counter
from typing import List, Dict

class PhysicianDataProcessor:
    def __init__(self, data_file: str = 'orthopedic_physicians.json'):
        with open(data_file, 'r') as f:
            self.data = json.load(f)
    
    def remove_duplicates(self) -> List[Dict]:
        """
        Remove duplicate physicians based on name and NPI
        """
        seen = set()
        unique_data = []
        
        for entry in self.data:
            # Create a unique key
            name = entry['name'].lower().strip()
            npi = entry.get('npi_data', {}).get('npi', '') if entry.get('npi_data') else ''
            
            key = f"{name}_{npi}"
            
            if key not in seen:
                seen.add(key)
                unique_data.append(entry)
        
        print(f"Removed {len(self.data) - len(unique_data)} duplicates")
        return unique_data
    
    def standardize_names(self) -> None:
        """
        Standardize physician name formats
        """
        for entry in self.data:
            name = entry['name']
            # Remove extra whitespace
            name = re.sub(r'\s+', ' ', name.strip())
            # Capitalize properly
            name = ' '.join(word.capitalize() for word in name.split())
            entry['name'] = name
    
    def get_physicians_without_npi(self) -> List[Dict]:
        """
        Get list of physicians without NPI data
        """
        no_npi = [entry for entry in self.data if not entry.get('npi_data')]
        return no_npi
    
    def get_statistics(self) -> Dict:
        """
        Generate statistics about the collected data
        """
        total = len(self.data)
        with_npi = sum(1 for entry in self.data if entry.get('npi_data'))
        without_npi = total - with_npi
        
        # Count by source PDF  (v2 stores source_pdfs as a list per record)
        sources = Counter()
        for entry in self.data:
            for pdf in entry.get('source_pdfs', []):
                sources[pdf] += 1
        
        # Count by specialty
        specialties = []
        for entry in self.data:
            if entry.get('npi_data') and entry['npi_data'].get('taxonomies'):
                specialties.extend(entry['npi_data']['taxonomies'])
        specialty_counts = Counter(specialties)
        
        stats = {
            'total_physicians': total,
            'with_npi': with_npi,
            'without_npi': without_npi,
            'completion_rate': f"{(with_npi/total*100):.1f}%" if total > 0 else "0%",
            'unique_sources': len(sources),
            'top_sources': dict(sources.most_common(5)),
            'top_specialties': dict(specialty_counts.most_common(10))
        }
        
        return stats
    
    def export_to_csv(self, filename: str = 'physicians_export.csv'):
        """
        Export data to CSV format
        """
        import csv
        
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            fieldnames = ['name', 'npi', 'credential', 'specialties', 'city', 'state', 'source_pdfs']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            
            writer.writeheader()
            for entry in self.data:
                row = {
                    'name': entry['name'],
                    'npi': '',
                    'credential': '',
                    'specialties': '',
                    'city': '',
                    'state': '',
                    'source_pdfs': '; '.join(entry.get('source_pdfs', []))
                }
                
                if entry.get('npi_data'):
                    npi_data = entry['npi_data']
                    row['npi'] = npi_data.get('npi', '')
                    row['credential'] = npi_data.get('credential', '')
                    row['specialties'] = '; '.join(npi_data.get('taxonomies', []))
                    
                    # Get primary address
                    addresses = npi_data.get('addresses', [])
                    if addresses:
                        primary = next((a for a in addresses if a.get('address_purpose') == 'LOCATION'), addresses[0])
                        row['city'] = primary.get('city', '')
                        row['state'] = primary.get('state', '')
                
                writer.writerow(row)
        
        print(f"Data exported to {filename}")
    
    def create_manual_review_list(self, filename: str = 'manual_review.txt'):
        """
        Create a list of physicians needing manual NPI lookup
        """
        no_npi = self.get_physicians_without_npi()
        
        with open(filename, 'w') as f:
            f.write("PHYSICIANS NEEDING MANUAL NPI LOOKUP\n")
            f.write("="*50 + "\n\n")
            
            for i, entry in enumerate(no_npi, 1):
                f.write(f"{i}. {entry['name']}\n")
                f.write(f"   Source: {'; '.join(entry.get('source_pdfs', ['Unknown']))}\n")
                f.write(f"   NPI: ___________________\n")
                f.write(f"   Practice: ___________________\n\n")
        
        print(f"Manual review list created: {filename}")


def main():
    print("Loading physician data...")
    processor = PhysicianDataProcessor()
    
    # Standardize names
    print("\nStandardizing names...")
    processor.standardize_names()
    
    # Remove duplicates
    print("\nRemoving duplicates...")
    processor.data = processor.remove_duplicates()
    
    # Get statistics
    print("\n" + "="*50)
    print("DATA STATISTICS")
    print("="*50)
    stats = processor.get_statistics()
    for key, value in stats.items():
        print(f"{key.replace('_', ' ').title()}: {value}")
    
    # Export to CSV
    print("\n" + "="*50)
    print("EXPORTING DATA")
    print("="*50)
    processor.export_to_csv()
    
    # Create manual review list
    no_npi = processor.get_physicians_without_npi()
    if no_npi:
        print(f"\n{len(no_npi)} physicians need manual NPI lookup")
        processor.create_manual_review_list()
    
    # Save cleaned data
    with open('orthopedic_physicians_cleaned.json', 'w') as f:
        json.dump(processor.data, f, indent=2)
    print("\nCleaned data saved to: orthopedic_physicians_cleaned.json")


if __name__ == "__main__":
    main()
