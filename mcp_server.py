"""MCP server that exposes the Clinical Trial Agent's trial search as a tool."""

from typing import Literal

from mcp.server.fastmcp import FastMCP

from services.clinicaltrials_api import ClinicalTrialsAPI
from services.institution_registry import InstitutionRegistry

mcp = FastMCP("clinical-trials")
api = ClinicalTrialsAPI()
registry = InstitutionRegistry()


@mcp.tool()
def search_clinical_trials(
    condition: str,
    location: str,
    recruiting_status: Literal["recruiting", "not_yet_recruiting", "active", "all"] = "recruiting",
    max_results: int = 20,
) -> dict:


    """
    Search ClinicalTrials.gov for trials matching a condition near a location.

    Args:
        condition: Medical condition or disease (e.g., "spinal cord injury")
        location: Patient's city and state, or state (e.g., "Denver, CO", "Colorado")
        recruiting_status: Trial recruitment status to filter on
        max_results: Maximum number of trials to return
    """
    return api.search_studies(condition, location, recruiting_status, max_results)


@mcp.tool()
def get_trial_details(nct_id: str, location: str | None = None) -> dict:
    """
    Get the full details and REAL contact information (coordinator names, phone numbers,
    emails) for one trial from ClinicalTrials.gov. Only report contact details this tool
    returns; never guess or invent them.

    Args:
        nct_id: NCT identifier for the trial (e.g., "NCT07227740")
        location: Patient's city and state (e.g., "Denver, CO"). Used to show only the sites near the patient.
    """
    return api.get_study_details(nct_id, location)


@mcp.tool()
def search_institutional_resources(location: str, specialties: list[str] | None = None) -> dict:
    """
    Search for research institutions with clinical trial programs near the patient.
    Returns local and national institutions with links to their trial finder pages.
    Use AFTER searching ClinicalTrials.gov to provide additional resources the patient
    can explore directly.

    Args:
        location: Patient's city and state (e.g., "Denver, CO")
        specialties: Medical specialties to filter by (e.g., ["cancer/oncology", "pulmonary"])
    """
    return registry.search_by_location(location, specialties, include_national=True)


if __name__ == "__main__":
    mcp.run(transport="stdio")
