# agent/orchestrator.py
"""
Core Agent Orchestrator - Complete version with logging
"""

import anthropic
import json
from typing import Dict, List, Any, Optional, Callable
from datetime import datetime
from agent.logger import AgentLogger
from agent.mcp_tools import MCPToolBridge
from services.clinicaltrials_api import ClinicalTrialsAPI
from services.institution_registry import InstitutionRegistry


class ClinicalTrialAgent:
    """
    Agentic AI orchestrator with real-time updates and logging
    """

    def __init__(
            self,
            api_key: str,
            model: str = "claude-sonnet-5-5",
            activity_callback: Optional[Callable] = None,
            enable_logging: bool = True,
            verbose_console: bool = False,
            use_mcp: bool = False

    ):
        # When use_mcp is True, the search tools come from mcp_server.py instead of the
        # built-in versions below. Default False keeps the original behaviour exactly.
        self.use_mcp = use_mcp
        self._trial_cache: Dict[str, Dict] = {}
        self._patient_location = ""
        self._mcp: Optional[MCPToolBridge] = None
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.conversation_history = []
        self.activity_callback = activity_callback
        self.ct_api = ClinicalTrialsAPI()
        self.institution_registry = InstitutionRegistry()

        # Initialize logger
        self.logger = AgentLogger(verbose_console=verbose_console) if enable_logging else None

    def _log_activity(self, activity_type: str, content: Any, **kwargs):
        """
        Send activity updates to UI and log file
        """
        # Send to UI callback
        if self.activity_callback:
            self.activity_callback({
                'type': activity_type,
                'content': content,
                'timestamp': datetime.now().isoformat(),
                **kwargs
            })

        # Write to log file
        if self.logger:
            if activity_type == 'start':
                self.logger.log_search_start(kwargs.get('patient_criteria', {}))
            elif activity_type == 'iteration':
                self.logger.log_iteration(kwargs.get('iteration', 0))
            elif activity_type == 'thinking':
                self.logger.log_thinking(content, kwargs.get('iteration', 0))
            elif activity_type == 'tool_call':
                self.logger.log_tool_call(
                    kwargs.get('tool_name', 'unknown'),
                    kwargs.get('tool_input', {}),
                    kwargs.get('iteration', 0)
                )
            elif activity_type == 'tool_result':
                self.logger.log_tool_result(
                    kwargs.get('tool_name', 'unknown'),
                    kwargs.get('result_summary', '')
                )
            elif activity_type == 'complete':
                self.logger.log_search_complete(
                    kwargs.get('iterations', 0),
                    success=True
                )

    def get_tool_definitions(self) -> List[Dict]:
        """
        Define tools that the agent can autonomously call.
        """
        return [
            {
                "name": "search_clinical_trials",
                "description": "Search ClinicalTrials.gov for trials matching patient criteria. IMPORTANT: Always include location to find trials near the patient. Returns list of trials with basic info.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "condition": {
                            "type": "string",
                            "description": "Medical condition or disease (e.g., 'liver disease', 'diabetes')"
                        },
                        "location": {
                            "type": "string",
                            "description": "Patient's city and state (e.g., 'Denver, CO', 'Colorado'). REQUIRED to find nearby trials."
                        },
                        "recruiting_status": {
                            "type": "string",
                            "description": "Trial recruitment status",
                            "enum": ["recruiting", "not_yet_recruiting", "active", "all"]
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of trials to return (default 20)"
                        }
                    },
                    "required": ["condition", "location"]
                }
            },
            {
                "name": "check_eligibility",
                "description": "Check if a patient meets eligibility criteria for specific trials. Use after searching to filter candidates.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "trial_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of NCT IDs to check eligibility for"
                        },
                        "patient_age": {
                            "type": "integer",
                            "description": "Patient age in years"
                        },
                        "patient_gender": {
                            "type": "string",
                            "enum": ["male", "female", "all"]
                        },
                        "conditions": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of patient's medical conditions"
                        }
                    },
                    "required": ["trial_ids", "patient_age", "patient_gender"]
                }
            },
            {
                "name": "rank_trials",
                "description": "Order trials from this search by where their nearest site is relative to the patient (same city, then same state, then elsewhere) and by recruiting status. Does NOT calculate distances in miles or relevance scores. Use after eligibility filtering.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "eligible_trial_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of NCT IDs that patient is eligible for"
                        },
                        "patient_location": {
                            "type": "string",
                            "description": "Patient's city and state (e.g., 'Denver, CO')"
                        }
                    },
                    "required": ["eligible_trial_ids"]
                }
            },
            {
                "name": "save_search_results",
                "description": "Save search results to database for future monitoring. Use at end of successful search.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "patient_id": {
                            "type": "string",
                            "description": "Unique patient identifier"
                        },
                        "search_criteria": {
                            "type": "object",
                            "description": "Original search parameters"
                        },
                        "matched_trials": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of NCT IDs that matched"
                        }
                    },
                    "required": ["patient_id", "search_criteria", "matched_trials"]
                }
            },
            {
                "name": "get_trial_details",
                "description": "Get the full details and REAL contact information (coordinator names, phone numbers, emails) for one trial from ClinicalTrials.gov. Call this for each trial you plan to recommend. Only report contact details this tool returns; never guess or invent them.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "nct_id": {
                            "type": "string",
                            "description": "NCT identifier for the trial (e.g., 'NCT07227740')"
                        },
                        "location": {
                            "type": "string",
                            "description": "Patient's city and state (e.g., 'Denver, CO'). Used to show only the sites near the patient."
                        }
                    },
                    "required": ["nct_id"]
                }
            },
            {
                "name": "search_institutional_resources",
                "description": "Search for research institutions with clinical trial programs near the patient's location. Returns local and national institutions with links to their trial finder pages. Use AFTER searching ClinicalTrials.gov to provide additional research resources the patient can explore directly.",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "location": {
                            "type": "string",
                            "description": "Patient's city and state (e.g., 'Denver, CO')"
                        },
                        "specialties": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional list of medical specialties to filter by (e.g., ['cancer/oncology', 'pulmonary'])"
                        }
                    },
                    "required": ["location"]
                }
            }
        ]

    def process_tool_call(self, tool_name: str, tool_input: Dict, iteration: int = 0) -> Dict:
        """
        Execute tool calls. In Phase 1, these are mocks.
        """

        # Tools served by the MCP server (only when MCP mode is on and connected)
        via_mcp = self._mcp is not None and tool_name in self._mcp.tool_names

        # Log the tool call to UI
        self._log_activity(
            'tool_call',
            f"Calling tool: {tool_name}" + (" (via MCP server)" if via_mcp else ""),
            tool_name=tool_name,
            tool_input=tool_input,
            iteration=iteration
        )

        if via_mcp:
            result = self._mcp.call_tool(tool_name, tool_input)
            if tool_name == "search_clinical_trials":
                self._remember_trials(result)
            return result

        # Mock implementations for demo purposes
        if tool_name == "search_clinical_trials":
            return self._mock_search_trials(tool_input)

        elif tool_name == "check_eligibility":
            return self._mock_check_eligibility(tool_input)

        elif tool_name == "rank_trials":
            return self._rank_trials(tool_input)

        elif tool_name == "save_search_results":
            return self._mock_save_results(tool_input)

        elif tool_name == "get_trial_details":
            return self._get_trial_details(tool_input)

        elif tool_name == "search_institutional_resources":
            return self._search_institutions(tool_input)

        else:
            return {"error": f"Unknown tool: {tool_name}"}

    def _mock_search_trials(self, params: Dict) -> Dict:
        """Mock trial search - returns realistic dummy data"""
        condition = params.get("condition", "").lower()
        # Use real API
        result = self.ct_api.search_studies(
            condition=params.get("condition", ""),
            location=params.get("location"),
            recruiting_status=params.get("recruiting_status", "recruiting"),
            max_results=params.get("max_results", 20)
        )

        self._remember_trials(result)
        return result

    def _mock_check_eligibility(self, params: Dict) -> Dict:
        """Mock eligibility check"""
        trial_ids = params.get("trial_ids", [])
        age = params.get("patient_age")

        # Simulate eligibility logic
        eligible = []
        ineligible = []

        for trial_id in trial_ids:
            if age and age >= 18 and age <= 75:
                eligible.append({
                    "nct_id": trial_id,
                    "eligible": True,
                    "reason": "Meets age criteria (18-75)"
                })
            else:
                ineligible.append({
                    "nct_id": trial_id,
                    "eligible": False,
                    "reason": f"Age {age} outside range (18-75)"
                })

        return {
            "eligible_count": len(eligible),
            "eligible_trials": eligible,
            "ineligible_trials": ineligible
        }

    def _remember_trials(self, result: Dict) -> None:
        """Keep this run's search results so rank_trials can use real trial data."""
        for trial in result.get("trials", []) if isinstance(result, dict) else []:
            if trial.get("nct_id"):
                self._trial_cache[trial["nct_id"]] = trial

    def _rank_trials(self, params: Dict) -> Dict:
        """
        Rank trials using only facts we actually have: where the trial's nearest site is
        relative to the patient, and recruiting status. No distances or scores are invented.
        """
        patient_location = params.get("patient_location") or self._patient_location or ""
        parts = [p.strip() for p in patient_location.split(",")]
        patient_city = parts[0].lower() if len(parts) > 1 else ""
        state_text = parts[-1] if parts and parts[-1] else ""
        patient_state = InstitutionRegistry.STATE_ABBREVIATIONS.get(state_text.upper(), state_text).lower()

        status_order = {"RECRUITING": 0, "NOT_YET_RECRUITING": 1, "ENROLLING_BY_INVITATION": 2}
        scored, unknown = [], []

        for index, trial_id in enumerate(params.get("eligible_trial_ids", [])):
            trial = self._trial_cache.get(trial_id)
            if not trial:
                unknown.append({"nct_id": trial_id,
                                "factors": ["Not found in this search's results, so it could not be ranked"]})
                continue

            loc_parts = [p.strip() for p in trial.get("location", "").split(",")]
            site_city = loc_parts[0].lower() if len(loc_parts) > 1 else ""
            site_state = loc_parts[-1].lower() if loc_parts and loc_parts[-1] else ""
            facility = trial.get("facility", "")
            where = ", ".join(x for x in (facility, trial.get("location", "")) if x)

            if patient_city and site_city == patient_city and site_state == patient_state:
                tier, factor = 0, f"Nearest listed site is in the patient's city: {where}"
            elif patient_state and site_state == patient_state:
                tier, factor = 1, f"Nearest listed site is in the patient's state: {where}"
            elif site_state:
                tier, factor = 2, f"Nearest listed site is outside the patient's state: {where}"
            else:
                tier, factor = 3, "No site location is listed"

            status = trial.get("status", "")
            scored.append(((tier, status_order.get(status, 3), index), {
                "nct_id": trial_id,
                "title": trial.get("title", ""),
                "status": status,
                "phase": trial.get("phase", ""),
                "location": trial.get("location", ""),
                "facility": facility,
                "factors": [factor, f"Status: {status or 'unknown'}"],
            }))

        ranked = [item for _, item in sorted(scored, key=lambda pair: pair[0])] + unknown
        for rank, item in enumerate(ranked, start=1):
            item["rank"] = rank

        return {
            "ranked_trials": ranked,
            "ranking_basis": "Ordered by (1) site location relative to the patient, (2) recruiting status. "
                             "Ties keep ClinicalTrials.gov's own relevance order.",
            "note": "No distances or relevance scores are calculated. Do not state distances in miles or "
                    "numeric scores; describe proximity using the city/state facts above, and use your own "
                    "judgment about how well each trial's topic fits the patient's conditions. A site in a "
                    "neighboring suburb counts as 'same state', not 'same city'."
        }

    def _mock_save_results(self, params: Dict) -> Dict:
        """Mock save to database"""
        return {
            "saved": True,
            "patient_id": params.get("patient_id"),
            "timestamp": datetime.now().isoformat(),
            "trials_saved": len(params.get("matched_trials", []))
        }

    def _get_trial_details(self, params: Dict) -> Dict:
        """Real trial details and contact information from ClinicalTrials.gov"""
        return self.ct_api.get_study_details(
            nct_id=params.get("nct_id", ""),
            location=params.get("location")
        )

    def _search_institutions(self, params: Dict) -> Dict:
        """Search institutional registry for research resources near patient"""
        return self.institution_registry.search_by_location(
            location=params.get("location", ""),
            specialties=params.get("specialties"),
            include_national=True
        )

    def run_autonomous_search(self, patient_criteria: Dict) -> Dict:
        """
        Run the agentic search. In MCP mode, starts the MCP server for the duration of
        the search and shuts it down afterwards. If the server cannot start, the search
        continues with the built-in tools.
        """
        if not self.use_mcp:
            return self._run_search(patient_criteria)

        bridge = MCPToolBridge()
        try:
            bridge.start()
            self._mcp = bridge
            self._log_activity('thinking', f"Connected to MCP server with tools: {', '.join(bridge.tool_names)}")
        except RuntimeError as e:
            bridge.close()
            self._log_activity('thinking', f"MCP server unavailable ({e}). Using built-in tools instead.")
        try:
            return self._run_search(patient_criteria)
        finally:
            self._mcp = None
            bridge.close()

    def _run_search(self, patient_criteria: Dict) -> Dict:
        """
        Main agentic workflow - Claude autonomously plans and executes trial matching.
        """

        # Fresh trial memory for ranking, and the patient's location
        self._trial_cache = {}
        self._patient_location = patient_criteria.get("location", "")

        # Log search start
        self._log_activity('start', 'Agent initialized and starting autonomous search',
                           patient_criteria=patient_criteria)

        system_prompt = """You are an expert clinical trial matching agent. Your goal is to autonomously find, filter, and rank clinical trials for patients.

When given patient criteria, you should:
1. Search for relevant trials using search_clinical_trials
2. Check eligibility using check_eligibility
3. Rank the eligible trials using rank_trials
4. For each trial you plan to recommend, call get_trial_details (pass the patient's location) to get its real contact information
5. Search for local and national research institutions using search_institutional_resources
6. Save the results using save_search_results

Be autonomous - decide which tools to use and in what order. If you get no results, try broadening the search criteria. If you get too many results, try adding more specific filters.

CRITICAL: Only recommend trials that are actively recruiting or not yet recruiting. Never recommend trials with a status of Completed, Terminated, Withdrawn, or Suspended — these are not available for patient enrollment. If a trial's status is anything other than "Recruiting" or "Not yet recruiting", exclude it from your final recommendations.

Always explain your reasoning for each step so the user can see your decision-making process.

IMPORTANT: In your final results:
- For each recommended trial, include a direct link to the trial on ClinicalTrials.gov using the format: https://clinicaltrials.gov/study/{NCT_ID} (e.g., https://clinicaltrials.gov/study/NCT03995238). Present the link as a clickable markdown link.
- For each recommended trial, include the contact name, phone number and email exactly as returned by get_trial_details, preferring contacts at sites near the patient. NEVER invent, guess or alter a phone number, email address or name. Do not state distances in miles or numeric match scores unless a tool actually returned them; describe proximity using the city/state facts from the tools. If get_trial_details lists no contact for a trial, say that no contact is listed and point the patient to the ClinicalTrials.gov link.
- After listing matched trials, include an "Additional Research Resources" section with local and national institutions the patient can contact directly. Include the institution name and a link to their trial finder page. These institutions may have trials not yet listed on ClinicalTrials.gov."""

        user_message = f"""Find clinical trials for a patient with the following criteria:

{json.dumps(patient_criteria, indent=2)}

Please autonomously search, filter, and rank trials. Show me your step-by-step reasoning."""

        messages = [{"role": "user", "content": user_message}]

        # Prompt caching: system prompt and tool definitions are identical across
        # every iteration of the agentic loop (and every search), so mark them as
        # ephemeral cache breakpoints. On cache hits, input tokens for these
        # blocks are billed at ~10% of the base rate.
        tools = self.get_tool_definitions()
        if self._mcp is not None:
            # Use the server's version of any tool it provides; keep the built-in
            # tools it doesn't (eligibility, ranking, saving, trial details).
            mcp_tools = self._mcp.tool_definitions()
            served = {t["name"] for t in mcp_tools}
            tools = [t for t in tools if t["name"] not in served] + mcp_tools
        tools[-1]["cache_control"] = {"type": "ephemeral"}
        system_blocks = [
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},
            }
        ]

        # Agentic loop - Claude continues calling tools until it's done
        iteration = 0
        max_iterations = 10  # Safety limit

        while iteration < max_iterations:
            iteration += 1

            # Log iteration start
            self._log_activity('iteration', f'Starting iteration {iteration}', iteration=iteration)

            response = self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=system_blocks,
                tools=tools,
                messages=messages
            )

            # Check if Claude wants to use tools
            if response.stop_reason == "tool_use":
                # Claude is being agentic - calling tools autonomously
                tool_results = []

                for block in response.content:
                    if block.type == "text":
                        # Log agent's reasoning
                        self._log_activity(
                            'thinking',
                            block.text,
                            iteration=iteration
                        )

                    elif block.type == "tool_use":
                        # Execute the tool Claude chose to use
                        tool_result = self.process_tool_call(
                            block.name,
                            block.input,
                            iteration
                        )

                        # Log tool result
                        self._log_activity(
                            'tool_result',
                            f"Tool {block.name} completed",
                            tool_name=block.name,
                            result_summary=f"Returned {len(str(tool_result))} chars"
                        )

                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(tool_result)
                        })

                # Add Claude's response and tool results to conversation
                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": tool_results})

            else:
                # Claude is done - no more tools to call
                self._log_activity('complete', 'Agent completed autonomous search', iterations=iteration)

                # Extract final response
                final_response = ""
                for block in response.content:
                    if block.type == "text":
                        final_response = block.text

                # Log final response
                if self.logger:
                    self.logger.log_final_response(final_response)

                return {
                    "success": True,
                    "final_response": final_response,
                    "iterations": iteration,
                    "conversation": messages,
                    "log_file": self.logger.get_log_path() if self.logger else None
                }

        # If we hit max iterations, gracefully extract whatever results were gathered
        self._log_activity('thinking', 'Max iterations reached — requesting final summary from agent', iteration=iteration)

        if self.logger:
            self.logger.log_error("Max iterations reached - attempting graceful fallback")

        # Ask Claude to summarize what it found so far (without tools)
        messages.append({
            "role": "user",
            "content": "You have reached the maximum number of iterations. Please provide your final summary and recommendations based on the trials you have found so far. Include ClinicalTrials.gov links for any trials you identified."
        })

        try:
            fallback_response = self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=system_blocks,
                messages=messages
            )

            final_response = ""
            for block in fallback_response.content:
                if block.type == "text":
                    final_response = block.text

            self._log_activity('complete', 'Agent completed via graceful fallback', iterations=iteration)

            if self.logger:
                self.logger.log_final_response(final_response)

            return {
                "success": True,
                "final_response": final_response,
                "iterations": iteration,
                "conversation": messages,
                "log_file": self.logger.get_log_path() if self.logger else None
            }

        except Exception as e:
            # If even the fallback fails, return a hard error
            if self.logger:
                self.logger.log_error(f"Graceful fallback also failed: {str(e)}")

            return {
                "success": False,
                "error": f"Max iterations reached and fallback failed: {str(e)}",
                "iterations": iteration,
                "log_file": self.logger.get_log_path() if self.logger else None
            }
