# services/clinicaltrials_api.py
"""
Real ClinicalTrials.gov API integration
API v2 Documentation: https://clinicaltrials.gov/data-api/api
"""

import re
import requests
from typing import Dict, List, Optional
import time

try:
    from services.institution_registry import InstitutionRegistry
except ModuleNotFoundError:  # running this file directly as a script
    from institution_registry import InstitutionRegistry


class ClinicalTrialsAPI:
    """
    Client for ClinicalTrials.gov API v2
    Free, no authentication required
    """

    BASE_URL = "https://clinicaltrials.gov/api/v2"

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()

    def _find_best_location(self, locations: List[Dict], patient_location: Optional[str] = None) -> Dict:
        """
        Find the trial location closest to the patient.
        Matches by state first, then city, falling back to the first location.

        Args:
            locations: List of location dicts from the API
            patient_location: Patient's location string (e.g., "Denver, CO")

        Returns:
            The best matching location dict
        """
        if not locations:
            return {}

        if not patient_location:
            return locations[0]

        # Parse patient location into city and state
        parts = [p.strip() for p in patient_location.split(",")]
        patient_city = parts[0].lower() if parts else ""
        patient_state = parts[1] if len(parts) > 1 else parts[0]
        # Expand abbreviations ("CO" -> "colorado") so state names are compared exactly;
        # a substring match would wrongly match "co" inside "british columbia".
        patient_state = InstitutionRegistry.STATE_ABBREVIATIONS.get(patient_state.upper(), patient_state).lower()

        # Score each location: city+state match = 2, state match = 1, no match = 0
        best_score = 0
        best_loc = locations[0]

        for loc in locations:
            score = 0
            loc_state = loc.get("state", "").lower()
            loc_city = loc.get("city", "").lower()

            # Check state match (handle both abbreviation and full name)
            if loc_state and loc_state == patient_state:
                score = 1
                # Check city match
                if loc_city and (patient_city in loc_city or loc_city in patient_city):
                    score = 2

            if score > best_score:
                best_score = score
                best_loc = loc

                # Perfect match - stop looking
                if score == 2:
                    break

        return best_loc

    def search_studies(
            self,
            condition: str,
            location: Optional[str] = None,
            recruiting_status: str = "RECRUITING",
            max_results: int = 20
    ) -> Dict:
        """
        Search for clinical trials

        Args:
            condition: Medical condition (e.g., "liver disease", "NAFLD")
            location: Location filter (e.g., "Colorado", "Denver")
            recruiting_status: RECRUITING, NOT_YET_RECRUITING, ACTIVE_NOT_RECRUITING, etc.
            max_results: Max number of results (default 20)

        Returns:
            Dict with trials_found and trials list
        """

        # Build query
        query_parts = [f"AREA[ConditionSearch]{condition}"]

        if location:
            query_parts.append(f"AREA[LocationSearch]{location}")

        # Map our status to API status
        status_map = {
            "recruiting": "RECRUITING",
            "not_yet_recruiting": "NOT_YET_RECRUITING",
            "active": "ACTIVE_NOT_RECRUITING",
            "all": None
        }
        api_status = status_map.get(recruiting_status.lower(), "RECRUITING")

        if api_status:
            query_parts.append(f"AREA[OverallStatus]{api_status}")

        query_string = " AND ".join(query_parts)

        # API parameters
        params = {
            "query.term": query_string,
            "pageSize": min(max_results, 100),  # API max is 100
            "format": "json",
            "fields": "NCTId,BriefTitle,OverallStatus,Phase,LocationCity,LocationState,LocationFacility"
        }

        try:
            response = self.session.get(
                f"{self.BASE_URL}/studies",
                params=params,
                timeout=self.timeout
            )
            response.raise_for_status()

            data = response.json()

            # Parse response
            studies = data.get("studies", [])

            # Statuses that indicate a trial is NOT available for enrollment
            excluded_statuses = {
                "COMPLETED", "TERMINATED", "WITHDRAWN", "SUSPENDED",
                "NO_LONGER_AVAILABLE", "UNKNOWN_STATUS"
            }

            trials = []
            for study in studies:
                protocol = study.get("protocolSection", {})
                id_module = protocol.get("identificationModule", {})
                status_module = protocol.get("statusModule", {})

                # Skip trials that are not actively recruiting
                overall_status = status_module.get("overallStatus", "").upper()
                if overall_status in excluded_statuses:
                    continue
                design_module = protocol.get("designModule", {})

                # Extract locations
                locations_module = protocol.get("contactsLocationsModule", {})
                locations = locations_module.get("locations", [])

                # Find the best location match for the patient
                location_str = "Location not specified"
                facility_str = ""
                if locations:
                    best_loc = self._find_best_location(locations, location)
                    city = best_loc.get("city", "")
                    state = best_loc.get("state", "")
                    facility = best_loc.get("facility", "")
                    if facility:
                        facility_str = facility
                    if city and state:
                        location_str = f"{city}, {state}"
                    elif state:
                        location_str = state

                trial = {
                    "nct_id": id_module.get("nctId", ""),
                    "title": id_module.get("briefTitle", ""),
                    "status": status_module.get("overallStatus", ""),
                    "phase": ", ".join(design_module.get("phases", ["N/A"])),
                    "location": location_str,
                    "facility": facility_str,
                    "total_sites": len(locations)
                }
                trials.append(trial)

            # A city match is exact, so nearby suburbs are missed (e.g. "Denver" misses
            # Englewood and Aurora). If a "City, State" search finds nothing, retry by state.
            if not trials and location and "," in location:
                state = location.split(",", 1)[1].strip()
                if state:
                    fallback = self.search_studies(condition, state, recruiting_status, max_results)
                    if fallback.get("trials"):
                        fallback["location_note"] = (
                            f"No trials are listed in '{location}' itself; "
                            f"showing trials anywhere in '{state}'."
                        )
                        return fallback

            return {
                "trials_found": len(trials),
                "trials": trials,
                "total_available": data.get("totalCount", 0)
            }

        except requests.exceptions.RequestException as e:
            return {
                "error": f"API request failed: {str(e)}",
                "trials_found": 0,
                "trials": []
            }

    @staticmethod
    def _clean_contacts(contacts: List[Dict]) -> List[Dict]:
        """Keep only contacts a patient could actually use (a phone number or an email)."""
        cleaned = []
        for c in contacts or []:
            if c.get("phone") or c.get("email"):
                cleaned.append({k: c[k] for k in ("name", "role", "phone", "email") if c.get(k)})
        return cleaned

    def get_study_details(self, nct_id: str, location: Optional[str] = None, max_sites: int = 10) -> Dict:
        """
        Get details and REAL contact information for a specific trial.

        Trials can have hundreds of sites, so only the sites in the patient's state are
        returned (recruiting ones first, then ones in the patient's city).

        Args:
            nct_id: NCT identifier (e.g., "NCT04234567")
            location: Patient location (e.g., "Denver, CO") used to choose which sites to show
            max_sites: Maximum number of sites to include

        Returns:
            Dict with trial information, central contacts and nearby site contacts
        """

        nct_id = (nct_id or "").strip().upper()
        if not re.fullmatch(r"NCT\d{8}", nct_id):
            return {"error": f"'{nct_id}' is not a valid NCT ID (expected a format like NCT01234567)"}

        params = {
            "query.term": f"AREA[NCTId]{nct_id}",
            "format": "json"
        }

        try:
            response = self.session.get(
                f"{self.BASE_URL}/studies",
                params=params,
                timeout=self.timeout
            )
            response.raise_for_status()

            data = response.json()
            studies = data.get("studies", [])

            if not studies:
                return {"error": f"Trial {nct_id} not found"}

            study = studies[0]
            protocol = study.get("protocolSection", {})

            # Extract key sections
            id_module = protocol.get("identificationModule", {})
            description_module = protocol.get("descriptionModule", {})
            eligibility_module = protocol.get("eligibilityModule", {})
            contacts_locations = protocol.get("contactsLocationsModule", {})

            status_module = protocol.get("statusModule", {})

            # Choose which sites to show: the patient's state only, best matches first
            all_sites = contacts_locations.get("locations", [])
            sites = all_sites
            if location:
                parts = [p.strip() for p in location.split(",")]
                city = parts[0].lower()
                state_text = parts[1] if len(parts) > 1 else parts[0]
                state = InstitutionRegistry.STATE_ABBREVIATIONS.get(state_text.upper(), state_text).lower()
                sites = [s for s in all_sites if s.get("state", "").lower() == state]

                def rank(s):
                    recruiting = 0 if s.get("status", "").upper() in ("RECRUITING", "NOT_YET_RECRUITING") else 1
                    in_city = 0 if city and city in s.get("city", "").lower() else 1
                    return (recruiting, in_city)

                sites = sorted(sites, key=rank)

            shown_sites = []
            for s in sites[:max_sites]:
                site = {
                    "facility": s.get("facility", ""),
                    "city": s.get("city", ""),
                    "state": s.get("state", ""),
                    "status": s.get("status", ""),
                }
                site_contacts = self._clean_contacts(s.get("contacts", []))
                if site_contacts:
                    site["contacts"] = site_contacts
                shown_sites.append(site)

            central_contacts = self._clean_contacts(contacts_locations.get("centralContacts", []))
            has_contact = bool(central_contacts) or any("contacts" in s for s in shown_sites)

            criteria = eligibility_module.get("eligibilityCriteria", "")
            if len(criteria) > 8000:
                criteria = criteria[:8000] + "\n[... truncated; see the ClinicalTrials.gov page for the rest]"

            return {
                "nct_id": nct_id,
                "title": id_module.get("briefTitle", ""),
                "status": status_module.get("overallStatus", ""),
                "url": f"https://clinicaltrials.gov/study/{nct_id}",
                "summary": description_module.get("briefSummary", ""),
                "eligibility_criteria": criteria,
                "min_age": eligibility_module.get("minimumAge", ""),
                "max_age": eligibility_module.get("maximumAge", ""),
                "sex": eligibility_module.get("sex", "ALL"),
                "central_contacts": central_contacts,
                "sites": shown_sites,
                "total_sites": len(all_sites),
                "sites_in_patient_state": len(sites) if location else None,
                "contact_note": None if has_contact else (
                    "No phone or email is listed for this trial"
                    + (" at sites in the patient's state" if location else "")
                    + ". Do not make one up; direct the patient to the ClinicalTrials.gov page."
                ),
            }

        except requests.exceptions.RequestException as e:
            return {"error": f"API request failed: {str(e)}"}


# Quick test
if __name__ == "__main__":
    api = ClinicalTrialsAPI()

    print("Testing ClinicalTrials.gov API...")
    print("=" * 60)

    # Test search
    results = api.search_studies(
        condition="NAFLD",
        location="Colorado",
        recruiting_status="recruiting",
        max_results=5
    )

    print(f"\nFound {results['trials_found']} trials")
    print(f"Total available: {results.get('total_available', 'N/A')}")

    for trial in results['trials']:
        print(f"\n{trial['nct_id']}: {trial['title']}")
        print(f"  Status: {trial['status']}")
        print(f"  Phase: {trial['phase']}")
        print(f"  Location: {trial['location']}")